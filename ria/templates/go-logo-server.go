package main

// Logo generator BS server. Go standard library only.

import (
	"encoding/json"
	"io"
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
		if r.Method == http.MethodGet && strings.HasSuffix(r.URL.Path, "/api/logo/history") {
			writeJSON(w, 200, map[string]any{"code": 0, "message": "ok", "data": map[string]any{"records": []any{}}})
			return
		}
		if r.Method == http.MethodPost && strings.HasSuffix(r.URL.Path, "/api/logo/generate") {
			body, _ := io.ReadAll(r.Body)
			var payload map[string]any
			if err := json.Unmarshal(body, &payload); err != nil {
				writeJSON(w, 422, map[string]any{"code": 422, "message": "请求参数不正确"})
				return
			}
			brand, _ := payload["brand"].(string)
			brand = strings.TrimSpace(brand)
			if brand == "" {
				writeJSON(w, 422, map[string]any{"code": 422, "message": "请输入品牌名称"})
				return
			}
			runes := []rune(brand)
			item := map[string]any{"seed": 1, "style": "letter", "styleLabel": "字母标", "name": brand, "svg": "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 200'><text x='100' y='112' text-anchor='middle'>" + string(runes[0]) + "</text></svg>"}
			writeJSON(w, 200, map[string]any{"code": 0, "message": "ok", "data": map[string]any{"brand": brand, "items": []any{item, item, item, item, item, item}}})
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
