package parsers

import (
	"github.com/ollama/ollama/api"
	"strings"
	"testing"
)

func TestArgosToolFreeQwenMarkup(t *testing.T) {
	for _, name := range []string{"qwen3.5"} {
		for _, tools := range [][]api.Tool{nil, {}} {
			for _, body := range []string{
				"Before <tool_call>\n<function=answer>\n<parameter=x>7</parameter>\n</parameter>\n</tool_call> After",
				"Before <tool_call><function=answer><parameter=x>7</parameter></function></tool_call> After",
				"Before <tool_call><function=answer>",
			} {
				for _, size := range []int{1, 7, len(body) + 50} {
					p := ParserForName(name)
					p.Init(tools, nil, &api.ThinkValue{Value: true})
					input := body
					wantThinking := ""
					if name == "qwen3.5" {
						input = "Reasoning stays separate.</think>" + body
						wantThinking = "Reasoning stays separate."
					}
					var content, thinking strings.Builder
					for i := 0; i < len(input); i += size {
						end := min(i+size, len(input))
						c, th, calls, err := p.Add(input[i:end], false)
						if err != nil {
							t.Fatalf("%s size%d: %v", name, size, err)
						}
						if len(calls) != 0 {
							t.Fatalf("%s: unexpected executable call", name)
						}
						content.WriteString(c)
						thinking.WriteString(th)
					}
					c, th, calls, err := p.Add("", true)
					if err != nil || len(calls) != 0 {
						t.Fatalf("%s final: calls=%v err=%v", name, calls, err)
					}
					content.WriteString(c)
					thinking.WriteString(th)
					if content.String() != body || thinking.String() != wantThinking {
						t.Fatalf("%s size%d: content=%q thinking=%q", name, size, content.String(), thinking.String())
					}
				}
			}
		}
	}
}

func TestArgosRegisteredToolsRemainStrict(t *testing.T) {
	for _, name := range []string{"qwen3-coder", "qwen3.5"} {
		tools := []api.Tool{{Type: "function", Function: api.ToolFunction{Name: "answer"}}}
		p := ParserForName(name)
		p.Init(tools, nil, &api.ThinkValue{Value: false})
		_, _, calls, err := p.Add("<tool_call><function=answer><parameter=x>7</parameter></function></tool_call>", true)
		if err != nil || len(calls) != 1 || calls[0].Function.Name != "answer" {
			t.Fatalf("%s valid calls=%v err=%v", name, calls, err)
		}
		p = ParserForName(name)
		p.Init(tools, nil, &api.ThinkValue{Value: false})
		_, _, calls, err = p.Add("<tool_call><function=answer></parameter></tool_call>", true)
		if err == nil || len(calls) != 0 {
			t.Fatalf("%s malformed real tool accepted", name)
		}
	}
}

func TestArgosToolPolicyInitDiscardsPreviousBuffer(t *testing.T) {
	p := &Qwen35Parser{}
	tools := []api.Tool{{Type: "function", Function: api.ToolFunction{Name: "answer"}}}
	p.Init(tools, nil, &api.ThinkValue{Value: false})
	p.Add("<tool_call><function=old>", false)
	p.Init(nil, nil, &api.ThinkValue{Value: false})
	c, _, calls, err := p.Add("fresh plain answer", true)
	if err != nil || len(calls) != 0 || c != "fresh plain answer" {
		t.Fatalf("stale tool buffer crossed request: %q %v %v", c, calls, err)
	}
	p.Init(tools, nil, &api.ThinkValue{Value: false})
	_, _, calls, err = p.Add("<tool_call><function=answer></function></tool_call>", true)
	if err != nil || len(calls) != 1 || calls[0].Function.Index != 0 {
		t.Fatalf("new tool request failed: %v %v", calls, err)
	}
}
