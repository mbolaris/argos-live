package server

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"strings"
	"testing"

	"github.com/gin-gonic/gin"
	"github.com/ollama/ollama/api"
	"github.com/ollama/ollama/llm"
)

// Exercise the real HTTP handler and pinned parser with a synthetic runner;
// no model weights, network inference, GPU, or owner state is involved.
func TestArgosToolFreeChatRetainsTerminalUsage(t *testing.T) {
	gin.SetMode(gin.TestMode)
	body := "Before <tool_call>\n<function=answer>\n<parameter=x>7</parameter>\n</parameter>\n</tool_call> After"
	for _, stream := range []bool{false, true} {
		t.Run(map[bool]string{false: "single-json", true: "ndjson"}[stream], func(t *testing.T) {
			mock := mockRunner{CompletionFn: func(ctx context.Context, r llm.CompletionRequest, fn func(llm.CompletionResponse)) error {
				if r.Options.NumPredict != 4096 {
					t.Errorf("generation cap changed: %d", r.Options.NumPredict)
				}
				fn(llm.CompletionResponse{Content: "Reasoning stays separate.</think>" + body[:30]})
				fn(llm.CompletionResponse{Content: body[30:]})
				fn(llm.CompletionResponse{Done: true, DoneReason: llm.DoneReasonStop, PromptEvalCount: 19, EvalCount: 37})
				return nil
			}}
			s := newServerWithMockRunner(t, &mock)
			createParserModel(t, s, "argos-tool-free-chat", "qwen3.5")
			w := createRequest(t, s.ChatHandler, api.ChatRequest{Model: "argos-tool-free-chat", Messages: []api.Message{{Role: "user", Content: "synthetic task"}},
				Stream: &stream, Think: &api.ThinkValue{Value: true}, Options: map[string]any{"num_predict": 4096}})
			if w.Code != http.StatusOK {
				t.Fatalf("status=%d body=%s", w.Code, w.Body.String())
			}
			decoder := json.NewDecoder(w.Body)
			var content, thinking strings.Builder
			var terminal api.ChatResponse
			records := 0
			for {
				var row api.ChatResponse
				err := decoder.Decode(&row)
				if err == io.EOF {
					break
				}
				if err != nil {
					t.Fatal(err)
				}
				records++
				content.WriteString(row.Message.Content)
				thinking.WriteString(row.Message.Thinking)
				if len(row.Message.ToolCalls) != 0 {
					t.Fatal("tool-free request produced executable calls")
				}
				if row.Done {
					terminal = row
				}
			}
			if content.String() != body || thinking.String() != "Reasoning stays separate." {
				t.Fatalf("content=%q thinking=%q", content.String(), thinking.String())
			}
			if !terminal.Done || terminal.EvalCount != 37 || terminal.PromptEvalCount != 19 {
				t.Fatalf("terminal usage lost: %#v", terminal)
			}
			if !stream && records != 1 {
				t.Fatalf("single JSON returned %d records", records)
			}
		})
	}
}
