package main

import (
	"fmt"
	"net"
	"net/http"
	"os"
	"os/exec"
	"sync/atomic"
)

func main() {
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		panic(err)
	}
	var count atomic.Int32
	http.HandleFunc("/v1/responses", func(w http.ResponseWriter, r *http.Request) {
		n := count.Add(1)
		w.Header().Set("Content-Type", "text/event-stream")
		emit := func(name, body string) {
			fmt.Fprintf(w, "event: response.%s\ndata: {\"type\":\"response.%s\",%s}\n\n", name, name, body)
		}
		emit("created", fmt.Sprintf(`"response":{"id":"r%d"}`, n))
		if n <= 2 {
			tool := []string{"build_fixture", "inspect_fixture"}[n-1]
			emit("output_item.done", fmt.Sprintf(`"item":{"type":"function_call","name":"%s","arguments":"{}","call_id":"c%d","id":"f%d"}`, tool, n, n))
		} else {
			emit("output_item.done", `"item":{"id":"last","type":"message","role":"assistant","content":[{"type":"output_text","text":"done"}]}`)
		}
		emit("completed", fmt.Sprintf(`"response":{"id":"r%d","status":"completed","output":[]}`, n))
	})
	go http.Serve(l, nil)
	config := fmt.Sprintf(`model_provider="fixture"
model="gpt-5"
[model_providers.fixture]
name="Fixture"
base_url="http://%s/v1"
wire_api="responses"
`, l.Addr())
	if err := os.WriteFile(os.Getenv("CODEX_HOME")+"/config.toml", []byte(config), 0600); err != nil {
		panic(err)
	}
	c := exec.Command(os.Args[1], "app-server")
	c.Stdin, c.Stdout, c.Stderr = os.Stdin, os.Stdout, os.Stderr
	if err := c.Run(); err != nil {
		panic(err)
	}
}
