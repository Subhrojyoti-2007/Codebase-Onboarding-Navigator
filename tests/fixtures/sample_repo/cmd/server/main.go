package main

import (
	"net/http"
	"github.com/acme/sample-repo/cmd/workers"
)

func StartWorkerServer() {
	http.HandleFunc("/worker/enqueue", func(w http.ResponseWriter, r *http.Request) {
		workers.EnqueueSyncJob("demo")
	})
}
