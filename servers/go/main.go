package main

import (
	"fmt"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"runtime"
	"runtime/pprof"
	"time"
)

// heapProfileEnabled toggles the /debug/heap endpoint. It is read once at
// startup so the hot path is not impacted when profiling is disabled.
var heapProfileEnabled = os.Getenv("PROFILE_HEAP") == "1"

// heapProfileDir is where heap profiles are written when requested.
// Defaults to /tmp; harness sets HEAP_PROFILE_DIR=data/heap-profiles.
var heapProfileDir = func() string {
	if d := os.Getenv("HEAP_PROFILE_DIR"); d != "" {
		return d
	}
	return "/tmp"
}()

func main() {
	port := os.Getenv("PORT")
	if port == "" {
		port = "8080"
	}

	db, err := openDB()
	if err != nil {
		log.Fatalf("failed to open database: %v", err)
	}
	defer db.Close()

	mux := http.NewServeMux()

	// Route: /items  and  /items/<id>
	mux.HandleFunc("/items", func(w http.ResponseWriter, r *http.Request) {
		switch r.Method {
		case http.MethodGet:
			handleListItems(db)(w, r)
		case http.MethodPost:
			handleCreateItem(db)(w, r)
		default:
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		}
	})

	mux.HandleFunc("/items/", func(w http.ResponseWriter, r *http.Request) {
		switch r.Method {
		case http.MethodGet:
			handleGetItem(db)(w, r)
		case http.MethodPut:
			handleUpdateItem(db)(w, r)
		case http.MethodDelete:
			handleDeleteItem(db)(w, r)
		default:
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		}
	})

	// Heap profile endpoint (only registered when PROFILE_HEAP=1).
	// Writes a Go runtime/pprof heap profile to HEAP_PROFILE_DIR and returns the path.
	if heapProfileEnabled {
		mux.HandleFunc("/debug/heap", func(w http.ResponseWriter, r *http.Request) {
			ts := time.Now().UTC().Format("20060102T150405Z")
			path := filepath.Join(heapProfileDir, fmt.Sprintf("go-%d-%s.pprof", os.Getpid(), ts))
			f, err := os.Create(path)
			if err != nil {
				http.Error(w, "create: "+err.Error(), http.StatusInternalServerError)
				return
			}
			defer f.Close()
			runtime.GC()
			if err := pprof.WriteHeapProfile(f); err != nil {
				http.Error(w, "write: "+err.Error(), http.StatusInternalServerError)
				return
			}
			w.Header().Set("Content-Type", "application/json")
			fmt.Fprintf(w, `{"path":%q,"language":"go"}`, path)
		})
		log.Printf("heap profiling enabled (dir=%s)", heapProfileDir)
	}

	addr := "0.0.0.0:" + port
	log.Printf("listening on %s", addr)
	if err := http.ListenAndServe(addr, mux); err != nil {
		log.Fatalf("server error: %v", err)
	}
}
