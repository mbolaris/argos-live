"""Budget failures require current-turn evidence; legacy scoring stays unchanged."""
import copy,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'runtime'))
from argoslive import ability,auto_setup,bench_ability,bench_openclaw,budgeted,evaluation_context,results
from argoslive.assistant_trial import TrialTurnError

def receipt(primary=budgeted.CONTRACT['model']):
    return {'sha256':'a'*64,'model':{'primary':primary,
        'metadata':{'maxTokens':4096,'reasoning':True}},
        'configured_generation':{'model_params':{'think':True}}}

def usage(session='budget-turn',model='qwen3.8:27b'):
    return {'session_id':session,'provider':'ollama','model':model,
        'output_tokens':4096,'total_output_tokens':4096,'assistant_turns':1,
        'incomplete_turn':True,'no_visible_reply':True,'replay_invalid':True}

def cli():
    return {'meta':{'error':{'kind':'incomplete_turn'},'aborted':False,
        'finalAssistantMessageRawText':'','replayInvalid':True,'agentMeta':{'sessionId':'budget-turn',
            'provider':'ollama','model':'qwen3.8:27b','lastCallUsage':{'output':4096},
            'usage':{'output':4096},'assistantTurns':1,
            'credentialSource':'private secret must not be copied'}},
        'payloads':[{'text':'private fallback text','isError':True}]}

class BudgetEvidenceTests(unittest.TestCase):
    def test_extracts_only_safe_current_turn_usage(self):
        value=budgeted.empty_turn_usage(json.dumps(cli()).encode(),session='budget-turn',expected_model='qwen3.8:27b')
        self.assertEqual(value,usage())
        self.assertNotIn('private',repr(value))
        error=TrialTurnError('empty-reply',usage=value)
        self.assertEqual(str(error),'empty-reply')
        self.assertEqual(error.usage,value)
        self.assertIsNone(TrialTurnError('empty-reply',usage=dict(value,secret='private')).usage)

    def test_missing_mismatched_or_visible_reply_is_not_budget_proof(self):
        for field in ('session','model','aborted','visible','payload','usage','replay_type','error_kind'):
            value=cli()
            if field=='replay_type':value['meta']['replayInvalid']='true'
            if field=='error_kind':value['meta']['error']['kind']='compaction'
            if field=='session':value['meta']['agentMeta']['sessionId']='other-turn'
            if field=='model':value['meta']['agentMeta']['model']='other-model'
            if field=='aborted':value['meta']['aborted']=True
            if field=='visible':value['meta']['finalAssistantMessageRawText']='An actual answer'
            if field=='payload':value['payloads'][0]['isError']=False
            if field=='usage':value['meta']['agentMeta']['lastCallUsage']['output']=4096.0
            with self.subTest(field=field):
                self.assertIsNone(budgeted.empty_turn_usage(json.dumps(value).encode(),
                    session='budget-turn',expected_model='qwen3.8:27b'))
        self.assertIsNone(budgeted.empty_turn_usage(b'not json',session='budget-turn',expected_model='qwen3.8:27b'))

    def test_incomplete_turn_replay_flag_is_preserved_not_mistaken_for_bad_usage(self):
        for flag in (True,False):
            value=cli();value['meta']['replayInvalid']=flag
            extracted=budgeted.empty_turn_usage(json.dumps(value).encode(),session='budget-turn',expected_model='qwen3.8:27b')
            self.assertEqual(extracted,dict(usage(),replay_invalid=flag))
            evidence=budgeted.exhaustion_evidence(extracted,receipt())
            self.assertEqual(evidence['schema'],'argos-budget-exhaustion/2')
            self.assertTrue(budgeted.valid_evidence(evidence,config_sha256='a'*64))
        legacy=budgeted.exhaustion_evidence(dict(usage(),replay_invalid=False),receipt())
        legacy.pop('replay_invalid');legacy['schema']='argos-budget-exhaustion/1'
        self.assertTrue(budgeted.valid_evidence(legacy,config_sha256='a'*64))
        invalid=dict(legacy,schema='argos-budget-exhaustion/2',replay_invalid='true')
        self.assertFalse(budgeted.valid_evidence(invalid,config_sha256='a'*64))

    def test_configuration_is_checked_without_mutation(self):
        original=receipt();before=copy.deepcopy(original)
        budgeted.require_configuration(original)
        self.assertEqual(original,before)
        for edit in ('model','cap','think','override','missing'):
            value=copy.deepcopy(original)
            if edit=='model':value['model']['primary']='ollama/other'
            if edit=='cap':value['model']['metadata']['maxTokens']=8192
            if edit=='think':value['configured_generation']['model_params']['think']=False
            if edit=='override':value['configured_generation']['agent_params']={'num_predict':8192}
            if edit=='missing':value={}
            with self.subTest(edit=edit),self.assertRaises(ValueError):budgeted.require_configuration(value)

    def test_exhaustion_requires_exact_limit_and_configuration_binding(self):
        evidence=budgeted.exhaustion_evidence(usage(),receipt())
        self.assertTrue(budgeted.valid_evidence(evidence,config_sha256='a'*64))
        self.assertFalse(budgeted.valid_evidence(evidence,config_sha256='b'*64))
        self.assertIsNone(budgeted.exhaustion_evidence(dict(usage(),output_tokens=4095),receipt()))
        self.assertFalse(budgeted.valid_evidence(dict(evidence,limit_tokens=4096.0),config_sha256='a'*64))
        # The unchanged host can retry within an assistant turn. Never claim a
        # 4096-token total-task cap from the per-model-call configuration.
        retried=budgeted.exhaustion_evidence(dict(usage(),total_output_tokens=6220),receipt())
        self.assertTrue(budgeted.valid_evidence(retried,config_sha256='a'*64))
        self.assertEqual(retried['total_output_tokens'],6220)

class BudgetRunTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.home=Path(temporary.name);workspace=self.home/'.openclaw/workspace';workspace.mkdir(parents=True)
        value=auto_setup.conversation_config('qwen3.8:27b',workspace)
        value['agents']['defaults'].setdefault('models',{}).setdefault('ollama/qwen3.8:27b',{}).setdefault('params',{})['think']=True
        value['models']['providers']['ollama']['models'][0]['reasoning']=True
        (self.home/'.openclaw/openclaw.json').write_text(json.dumps(value),encoding='utf-8')
        patcher=patch.object(bench_openclaw,'model_manifest_digest',return_value=None);patcher.start();self.addCleanup(patcher.stop)

    def runner(self,mode='mixed',model='qwen3.8:27b'):
        tasks={item['prompt']:item for item in ability.load('mission-budget')['items']}
        class Runner:
            calls=0
            def turn(inner,prompt):
                inner.calls+=1;task=tasks[prompt]
                if mode=='all-budget' or inner.calls==1:
                    proof=None if mode=='unknown' else usage(f'budget-turn-{inner.calls}',model)
                    raise TrialTurnError('empty-reply',usage=proof)
                text=task['wrong'] if mode=='mixed' and inner.calls==2 else task['malformed'] if mode=='mixed' and inner.calls==3 else task['reference']
                return {'text':text,'session_id':f'answer-turn-{inner.calls}',
                    'provider':'ollama','model':model,'elapsed_seconds':.1,
                    'generation_usage':{'last_output_tokens':32,'total_output_tokens':32,'assistant_turns':1}}
        return Runner()

    def test_budget_wrong_and_format_failures_are_separate_and_persist(self):
        run=bench_openclaw.run(home=self.home,suite='mission-budget',runner=self.runner())
        self.assertEqual(run['state'],'completed')
        self.assertEqual({k:run['summary'][k] for k in ('correct','total','no_answers','wrong_answers','format_errors')},
            {'correct':27,'total':30,'no_answers':1,'wrong_answers':1,'format_errors':1})
        self.assertEqual(run['items'][0]['outcome'],'no_answer')
        self.assertTrue(results.validate(run))
        stored=results.Store(self.home/'.local/share/argos-live/results').load(run['id'])
        self.assertEqual(stored,run)
        from argoslive.web import improve
        row=improve.snapshot(self.home)['runs'][0]
        self.assertEqual((row['no_answers'],row['wrong_answers']),(1,1))
        self.assertEqual(row['measurement_boundary'],budgeted.BOUNDARY)
        reservation=json.loads((self.home/'.local/state/argos-live/workload/reservation.json').read_text())
        self.assertEqual(reservation['state'],'released')

    def set_params(self,**params):
        path=self.home/'.openclaw/openclaw.json';value=json.loads(path.read_text(encoding='utf-8'))
        value['agents']['defaults']['models']['ollama/qwen3.8:27b']['params'].update(params)
        path.write_text(json.dumps(value),encoding='utf-8');return path

    def test_suite_keeps_its_own_limit_when_the_owner_allows_longer_answers(self):
        before=evaluation_context.configuration(self.home)
        path=self.set_params(maxTokens=8192);raw=path.read_bytes()
        owner=evaluation_context.configuration_receipt(self.home)
        run=bench_openclaw.run(home=self.home,suite='mission-budget',runner=self.runner())
        self.assertEqual(run['state'],'completed');self.assertTrue(results.validate(run))
        self.assertEqual(run['prompt_fingerprint']['evaluation_config_sha256'],owner['sha256'])
        self.assertEqual(run['settings']['model']['metadata']['maxTokens'],4096)
        self.assertNotIn('8192',json.dumps(run['settings']))
        self.assertEqual(path.read_bytes(),raw)
        # The copy handed to the assistant is the one used before the change, and only for this suite.
        with evaluation_context.isolated(self.home,self.home/'.openclaw/workspace',output_tokens=4096) as (_h,config,_w):
            projected=json.loads(Path(config).read_text(encoding='utf-8'))
        self.assertNotIn('8192',json.dumps(projected))
        self.assertEqual(evaluation_context.configuration(self.home,output_tokens=4096),before)
        self.assertIn('8192',json.dumps(evaluation_context.configuration(self.home)))

    def test_refused_settings_never_take_the_lock(self):
        self.set_params(think=False)
        reservation=self.home/'.local/state/argos-live/workload/reservation.json'
        with self.assertRaisesRegex(ValueError,'think=true'):
            bench_openclaw.run(home=self.home,suite='mission-budget',runner=self.runner())
        with self.assertRaisesRegex(ValueError,'think=true'):
            bench_openclaw.main(['--suite','mission-budget','--home',str(self.home),'--results-dir',str(self.home/'r')])
        from argoslive.evaluation_jobs import Jobs
        with self.assertRaisesRegex(ValueError,'think=true'):Jobs(self.home).start('mission-budget')
        self.assertFalse(reservation.exists())

    def test_unknown_empty_stops_without_qualifying_a_miss(self):
        run=bench_openclaw.run(home=self.home,suite='mission-budget',runner=self.runner('unknown'))
        self.assertEqual((run['state'],run['failure_code']),('failed','unverified-no-answer'))
        self.assertEqual(run['items'],[])
        self.assertFalse(run['coverage']['complete'])

    def test_missing_usage_on_visible_answer_stops_the_run(self):
        runner=self.runner()
        original=runner.turn
        def missing(prompt):
            answer=original(prompt)
            answer.pop('generation_usage',None)
            return answer
        runner.turn=missing
        run=bench_openclaw.run(home=self.home,suite='mission-budget',runner=runner)
        self.assertEqual((run['state'],run['failure_code']),('failed','unverified-budget'))
        self.assertEqual(len(run['items']),1)
        self.assertFalse(run['coverage']['complete'])

    def test_all_no_answers_still_have_verified_identity_and_release(self):
        run=bench_openclaw.run(home=self.home,suite='mission-budget',runner=self.runner('all-budget'))
        self.assertEqual(run['model'],budgeted.CONTRACT['model'])
        self.assertEqual(run['summary']['no_answers'],30)
        self.assertEqual(run['summary']['format_errors'],0)
        for mutation in ('proof','config','session','legacy'):
            changed=copy.deepcopy(run)
            if mutation=='proof':changed['items'][0]['budget_evidence']['output_tokens']=4095
            if mutation=='config':changed['items'][0]['budget_evidence']['config_sha256']='b'*64
            if mutation=='session':
                changed['items'][1]['session_id']=changed['items'][0]['session_id']
                changed['items'][1]['budget_evidence']['session_id']=changed['items'][0]['session_id']
            if mutation=='legacy':changed['suite']='openclaw-mission-ops'
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):results.validate(changed)

    def test_model_only_path_refuses_the_fixed_budget_track(self):
        with self.assertRaisesRegex(ValueError,'OpenClaw assistant path'):
            bench_ability.run(None,'qwen3.8:27b',suite='mission-budget')

    def test_new_track_has_no_keep_rule_and_comparison_reports_budget_failures(self):
        from argoslive import instruction_changes
        run=bench_openclaw.run(home=self.home,suite='mission-budget',runner=self.runner())
        second=copy.deepcopy(run);second['id']='b'*32
        comparison=results.compare([run,second])
        self.assertEqual(comparison['runs'][0]['no_answers'],1)
        for policy in instruction_changes.KEEP_POLICIES.values():
            self.assertNotIn('openclaw-mission-budget',policy.get('minimum_correct_delta',{}))
            self.assertNotIn(run['suite_version'],policy.get('partition_keep_rules',{}))
            self.assertNotIn(run['suite_version'],policy.get('category_keep_rules',{}))

    def test_legacy_1_0_0_result_remains_valid_after_expansion(self):
        from argoslive.bench_ability import summaries
        run=bench_openclaw.run(home=self.home,suite='mission-budget',runner=self.runner())
        original_ids={item['id'] for item in ability.load('mission-budget',version='1.0.0')['items']}
        run['id']='c'*32
        run['suite_version']='argos-openclaw-ability/mission-budget/1.0.0'
        run['budget_contract']=budgeted.CONTRACT_100
        run['items']=[item for item in run['items'] if item['item_id'] in original_ids]
        run['coverage']={'completed':24,'total':24,'complete':True}
        run['summary']=summaries(run['items'])
        self.assertTrue(results.validate(run))

    def test_explicit_installed_model_runs_in_isolated_profile_without_live_config_change(self):
        model_tag='hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M'
        config_path=self.home/'.openclaw/openclaw.json'
        original=config_path.read_bytes()
        digest='sha256:'+'d'*64
        with patch.object(bench_openclaw,'model_manifest_digest',return_value=digest):
            run=bench_openclaw.run(home=self.home,suite='mission-budget',
                runner=self.runner(model=model_tag),model_tag=model_tag)
        self.assertEqual(config_path.read_bytes(),original)
        self.assertEqual(run['suite_version'],'argos-openclaw-ability/mission-budget/1.0.1')
        self.assertEqual(run['model'],'ollama/'+model_tag)
        self.assertEqual(run['manifest_digest'],digest)
        self.assertEqual(run['settings']['model']['primary'],'ollama/'+model_tag)
        self.assertEqual(run['budget_contract'],budgeted.CONTRACT_101)
        self.assertTrue(results.validate(run))

    def test_explicit_model_tag_requires_a_verified_installed_digest_before_running(self):
        config_path=self.home/'.openclaw/openclaw.json'
        original=config_path.read_bytes()
        model_tag='hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M'
        runner=self.runner(model=model_tag)
        with self.assertRaisesRegex(ValueError,'verified digest'):
            bench_openclaw.run(home=self.home,suite='mission-budget',runner=runner,model_tag=model_tag)
        self.assertEqual(runner.calls,0)
        self.assertEqual(config_path.read_bytes(),original)

if __name__=='__main__':unittest.main()
