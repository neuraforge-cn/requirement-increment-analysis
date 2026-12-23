package main

// Generic BS server. Go standard library only.

import (
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"strings"
)

func rootDir() string {
	cwd, _ := os.Getwd()
	if _, err := os.Stat(filepath.Join(cwd, "index.html")); err == nil {
		return cwd
	}
	parent := filepath.Dir(cwd)
	if _, err := os.Stat(filepath.Join(parent, "index.html")); err == nil {
		return parent
	}
	return cwd
}

func writeJSON(w http.ResponseWriter, status int, payload any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(payload)
}

func main() {
	root := rootDir()
	http.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/" || r.URL.Path == "/index.html" || r.URL.Path == "/develop" || r.URL.Path == "/develop/" || r.URL.Path == "/app" || r.URL.Path == "/app/" {
			http.ServeFile(w, r, filepath.Join(root, "index.html"))
			return
		}
		if r.Method == http.MethodGet && (strings.HasSuffix(r.URL.Path, "/health") || strings.HasSuffix(r.URL.Path, "/api/health")) {
			writeJSON(w, 200, map[string]any{"code": 0, "message": "ok", "data": map[string]any{"status": "ok"}})
			return
		}
		writeJSON(w, 404, map[string]any{"code": 404, "message": "页面不存在"})
	})
	port := os.Getenv("PORT")
	if port == "" {
		port = "8080"
	}
	_ = http.ListenAndServe(":"+port, nil)
}
