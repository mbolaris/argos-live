import net from 'node:net';

const TOOLS = new Map([
  ['argos_evaluate', 'evaluation'], ['argos_compare', 'compare'], ['argos_log', 'log'],
  ['argos_evaluate_wait', 'evaluation_wait'],
  ['argos_evaluate_status', 'evaluation_status'],
  ['argos_inspect', 'inspect'], ['argos_audit_instructions', 'audit'],
  ['argos_edit_instructions', 'edit'], ['argos_resolve_instructions', 'resolve'],
  ['argos_adopt_external_instruction_edit', 'adopt'],
  ['argos_proctor_start', 'proctor_start'], ['argos_proctor_status', 'proctor_status'],
  ['argos_proctor_item', 'proctor_item'], ['argos_proctor_answer', 'proctor_answer'],
  ['argos_proctor_continue', 'proctor_continue'], ['argos_proctor_submit', 'proctor_submit'],
  ['argos_proctor_feedback', 'proctor_feedback'],
  ['argos_ssh_status', 'ssh_status'],
]);

// Fixed text for each host refusal code (controller_bridge.TOOL_REFUSAL_CODES).
// Nothing from the host message or the agent's arguments is echoed.
const REFUSAL_GUIDANCE = Object.freeze({
  'campaign-stop-requested': 'the owner asked this campaign to stop; report what you have and end the turn.',
  'unsupported-evaluation-request': 'send only a supported suite name to argos_evaluate.',
  'evaluation-limit-reached': 'this campaign has used all its evaluations; compare, log and audit the saved runs instead.',
  'no-owner-suite': 'the owner selected no evaluation suite; report that the task is not measured instead of evaluating or changing instructions.',
  'owner-suite-mismatch': 'evaluate only the exact suite the owner selected for this campaign.',
  'runs-outside-owner-suite': 'every run you compare or cite for a change must come from the owner-selected suite; choose run IDs from that suite.',
  'no-room-for-a-gain': 'the saved baseline is already so high that no change could meet the keep rule; log the saved run, audit, and report that this suite has no room left.',
  'more-baselines-needed': 'the keep rule for this suite adds up a fixed number of runs (repeats_each in argos_inspect); save that many baselines before changing the instructions.',
  'runs-complete': 'these instructions already have every run the keep rule adds up; compare and log them, then make or resolve your one change.',
});

export function registerAdmission(api) {
  if (api.pluginConfig?.hostAdmission !== true) return null;
  const socketPath = process.env.ARGOS_CONTROLLER_SOCKET;
  const auth = process.env.ARGOS_CONTROLLER_SECRET;
  const turns = new Map();
  const bindings = new Map();
  const diagnostics = new Map();

  function request(value, signal, onUpdate) {
    return new Promise((resolve, reject) => {
      const fail = () => reject(new Error('Host controller admission is unavailable.'));
      if (!socketPath || !auth) return fail();
      const socket = net.createConnection(socketPath);
      socket.setEncoding('utf8');
      let output = '';
      let bytes = 0;
      let settled = false;
      const settleError = () => {
        if (settled) return;
        settled = true;
        fail();
      };
      const abort = () => socket.destroy(new Error('Controller request cancelled'));
      if (signal?.aborted) abort();
      else signal?.addEventListener('abort', abort, {once: true});
      socket.setTimeout(31 * 60 * 1000, abort);
      socket.on('connect', () => socket.write(JSON.stringify({...value, auth}) + '\n'));
      socket.on('data', (chunk) => {
        bytes += Buffer.byteLength(chunk);
        if (bytes > 2 * 1024 * 1024) return abort();
        output += chunk;
        let boundary;
        while ((boundary = output.indexOf('\n')) >= 0) {
          const line = output.slice(0, boundary);
          output = output.slice(boundary + 1);
          let frame;
          try { frame = JSON.parse(line); }
          catch { return settleError(); }
          if (frame?.status === 'progress') {
            if (frame.progress && onUpdate) {
              const progress = frame.progress;
              const text = progress.phase === 'scored'
                ? `Evaluation ${progress.completed}/${progress.total}: ${progress.passed ? 'passed' : 'not passed'}.`
                : `Working on evaluation ${Number(progress.completed ?? 0) + 1}/${progress.total}.`;
              try { onUpdate({content:[{type:'text',text}], details:{progress}}); }
              catch { /* Progress display cannot own or cancel host work. */ }
            }
            continue;
          }
          if (settled) return;
          settled = true;
          resolve(frame);
          socket.end();
          return;
        }
      });
      socket.on('error', settleError);
      socket.on('close', () => {
        signal?.removeEventListener('abort', abort);
        if (!settled) settleError();
      });
    });
  }

  api.on('before_agent_run', async (_event, ctx) => {
    try {
      const value = await request({op:'begin', run_id:ctx.runId, session_id:ctx.sessionId,
        session_key:ctx.sessionKey, trigger:ctx.trigger});
      if (value.status !== 'admitted' || typeof value.turn_token !== 'string') {
        const reason = value.status === 'busy' ? 'Host controller slot is busy' :
          value.status === 'denied' && value.failure_code === 'session-binding'
            ? 'Host controller rejected session binding' :
          value.status === 'failed' ? 'Host controller request was rejected' :
          'Host controller returned an invalid admission response';
        // OpenClaw wraps hook blocks for the SDK response. Supplying the same
        // fixed, bounded text as `message` lets the host classify this known
        // admission outcome without exporting arbitrary hook or model text.
        return {outcome:'block', reason, message:reason};
      }
      turns.set(ctx.runId, value.turn_token);
      diagnostics.set(ctx.runId, {tool_hooks:0, bound_calls:0, executions:0,
        rejected:{unknown_tool:0, missing_admission:0, invalid_call_id:0, stale_binding:0}});
      return {outcome:'pass'};
    } catch {
      const reason = 'Host controller admission failed';
      return {outcome:'block', reason, message:reason};
    }
  });
  api.on('before_tool_call', (event, ctx) => {
    const runId = event.runId ?? ctx.runId;
    const callId = event.toolCallId ?? ctx.toolCallId;
    const token = turns.get(runId);
    const stats = diagnostics.get(runId);
    if (stats) stats.tool_hooks++;
    if (!TOOLS.has(event.toolName)) {
      if (stats) stats.rejected.unknown_tool++;
      return {block:true, blockReason:'This controller scope permits only admitted Argos host tools'};
    }
    if (!token) {
      if (stats) stats.rejected.missing_admission++;
      return {block:true, blockReason:'This controller scope permits only admitted Argos host tools'};
    }
    if (typeof callId !== 'string') {
      if (stats) stats.rejected.invalid_call_id++;
      return {block:true, blockReason:'This controller scope permits only admitted Argos host tools'};
    }
    const prior = bindings.get(callId);
    if (prior && (prior.runId !== runId || prior.kind !== TOOLS.get(event.toolName))) {
      if (stats) stats.rejected.stale_binding++;
      return {block:true, blockReason:'Stale controller tool binding'};
    }
    bindings.set(callId, {runId, token, kind:TOOLS.get(event.toolName)});
    if (stats) stats.bound_calls++;
  });
  api.on('agent_end', async (_event, ctx) => {
    const token = turns.get(ctx.runId);
    if (!token) return;
    turns.delete(ctx.runId);
    for (const [key, binding] of bindings) if (binding.runId === ctx.runId) bindings.delete(key);
    const stats = diagnostics.get(ctx.runId);
    diagnostics.delete(ctx.runId);
    try { await request({op:'ended', run_id:ctx.runId, turn_token:token, diagnostics:stats}); }
    catch { /* Only the host supervisor may settle or release this scope. */ }
  });

  return {
    async execute(callId, kind, params, signal, onUpdate) {
      const bindingForStats = bindings.get(callId);
      const stats = bindingForStats && diagnostics.get(bindingForStats.runId);
      if (stats) stats.executions++;
      const binding = bindings.get(callId);
      bindings.delete(callId);
      if (!binding || binding.kind !== kind || turns.get(binding.runId) !== binding.token)
        throw new Error('Controller tool call has no current host admission.');
      const value = await request({op:'tool', run_id:binding.runId, turn_token:binding.token,
        call_id:callId, kind, params}, signal, onUpdate);
      if (value.status === 'busy') return {status:'busy', message:'Host workload needs attention',
        recovery_required:value.recovery_required === true};
      if (value.status === 'running') return value;
      if (value.status === 'refused' && Object.hasOwn(REFUSAL_GUIDANCE, value.refusal_code))
        throw new Error(`Host refused this request (${value.refusal_code}): ${REFUSAL_GUIDANCE[value.refusal_code]}`);
      if (value.status !== 'completed') throw new Error('Host controller tool did not complete.');
      return value.value;
    }
  };
}
