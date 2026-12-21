package main

// Doc KB BS server. Go standard library only.

import (
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"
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

func seedWorkspace() map[string]any {
	return map[string]any{
		"docs": []any{map[string]any{
			"id": "DOC-01", "type": "流程", "title": "需求管理与原型设计概述", "owner": "产品组",
			"desc": "说明单仓库多项目管理台的定位、闭环步骤与原型组织方式。",
			"updatedAt": "2026-12-19", "kb": []any{"KB-01"}, "sections": []any{"定位", "闭环步骤"},
			"body": "定位：单仓库维护多个业务项目原型。\n闭环步骤：登记原始需求、记录改造前基线、改造原型、回填全面理解。\n原始需求须逐字保留。",
			"suggestions": []any{}, "status": "fresh",
		}},
		"kb": []any{map[string]any{
			"id": "KB-01", "cat": "需求闭环", "title": "增量需求两段式记录",
			"points": "原始需求原文不改写；改造前记录基线快照；改造后沉淀全面理解与边界。",
			"requiredSections": []any{"角色分工"}, "requiredTerms": []any{"原始需求"}, "forbiddenTerms": []any{},
			"canonical": map[string]any{}, "appliesToTypes": []any{"流程", "需求"},
		}},
		"history":    []any{},
		"lastScanAt": "",
	}
}

func saveWorkspace(root string, workspace map[string]any) map[string]any {
	path := filepath.Join(root, "data", "workspace.json")
	_ = os.MkdirAll(filepath.Dir(path), 0o755)
	raw, _ := json.MarshalIndent(workspace, "", "  ")
	_ = os.WriteFile(path, append(raw, '\n'), 0o644)
	return workspace
}

func loadWorkspace(root string) map[string]any {
	raw, err := os.ReadFile(filepath.Join(root, "data", "workspace.json"))
	if err != nil {
		return saveWorkspace(root, seedWorkspace())
	}
	var workspace map[string]any
	_ = json.Unmarshal(raw, &workspace)
	return workspace
}

func asMaps(value any) []map[string]any {
	items, _ := value.([]any)
	out := make([]map[string]any, 0, len(items))
	for _, item := range items {
		if mapped, ok := item.(map[string]any); ok {
			out = append(out, mapped)
		}
	}
	return out
}

func scanDoc(doc map[string]any, kbItems []map[string]any) {
	suggestions := []any{}
	body, _ := doc["body"].(string)
	docType, _ := doc["type"].(string)
	for _, kb := range kbItems {
		applies := asStrings(kb["appliesToTypes"])
		if len(applies) > 0 && !contains(applies, docType) {
			continue
		}
		for _, section := range asStrings(kb["requiredSections"]) {
			if !contains(asStrings(doc["sections"]), section) {
				suggestions = append(suggestions, map[string]any{"title": "补充章节：" + section, "desc": "按知识补齐章节 " + section + "。", "patch": map[string]any{"sections": append(asStrings(doc["sections"]), section)}})
			}
		}
		for _, term := range asStrings(kb["requiredTerms"]) {
			if !strings.Contains(body, term) {
				suggestions = append(suggestions, map[string]any{"title": "补齐术语：" + term, "desc": "正文缺少必备术语 " + term + "。", "patch": map[string]any{"body": body + "\n" + term}})
			}
		}
		kbID, _ := kb["id"].(string)
		if kbID != "" && !contains(asStrings(doc["kb"]), kbID) {
			title, _ := kb["title"].(string)
			suggestions = append(suggestions, map[string]any{"title": "补齐关联：" + title, "desc": "文档尚未关联对应知识条目。", "patch": map[string]any{"kb": append(asStrings(doc["kb"]), kbID)}})
		}
	}
	doc["suggestions"] = suggestions
	if len(suggestions) > 0 {
		doc["status"] = "review"
	} else {
		doc["status"] = "fresh"
	}
}

func asStrings(value any) []string {
	switch typed := value.(type) {
	case []any:
		out := make([]string, 0, len(typed))
		for _, item := range typed {
			out = append(out, strings.TrimSpace(toString(item)))
		}
		return out
	case []string:
		return typed
	default:
		return []string{}
	}
}

func toString(value any) string {
	text, _ := value.(string)
	return text
}

func contains(items []string, target string) bool {
	for _, item := range items {
		if item == target {
			return true
		}
	}
	return false
}

func scanAll(root string, workspace map[string]any) map[string]any {
	kbItems := asMaps(workspace["kb"])
	for _, doc := range asMaps(workspace["docs"]) {
		scanDoc(doc, kbItems)
	}
	today := time.Now().Format("2006-01-02")
	workspace["lastScanAt"] = today
	history, _ := workspace["history"].([]any)
	workspace["history"] = append([]any{map[string]any{"at": today, "action": "扫描", "detail": "按知识库扫描优化"}}, history...)
	return saveWorkspace(root, workspace)
}

func readJSON(r *http.Request) (map[string]any, error) {
	raw, err := io.ReadAll(r.Body)
	if err != nil {
		return nil, err
	}
	payload := map[string]any{}
	if len(raw) == 0 {
		return payload, nil
	}
	err = json.Unmarshal(raw, &payload)
	return payload, err
}

func main() {
	root := rootDir()
	http.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/" || r.URL.Path == "/index.html" || r.URL.Path == "/develop" || r.URL.Path == "/develop/" || r.URL.Path == "/app" || r.URL.Path == "/app/" {
			http.ServeFile(w, r, filepath.Join(root, "index.html"))
			return
		}
		if r.Method == http.MethodGet && strings.HasSuffix(r.URL.Path, "/api/dockb/workspace") {
			writeJSON(w, 200, map[string]any{"code": 0, "message": "ok", "data": loadWorkspace(root)})
			return
		}
		workspace := loadWorkspace(root)
		if r.Method == http.MethodPost && strings.HasSuffix(r.URL.Path, "/api/dockb/scan") {
			writeJSON(w, 200, map[string]any{"code": 0, "message": "ok", "data": scanAll(root, workspace)})
			return
		}
		if r.Method == http.MethodPost && strings.HasSuffix(r.URL.Path, "/api/dockb/adopt") {
			payload, err := readJSON(r)
			if err != nil {
				writeJSON(w, 422, map[string]any{"code": 422, "message": "请求参数不正确"})
				return
			}
			docID, _ := payload["docId"].(string)
			title, _ := payload["title"].(string)
			var target map[string]any
			for _, doc := range asMaps(workspace["docs"]) {
				if doc["id"] == docID {
					target = doc
					break
				}
			}
			if target == nil {
				writeJSON(w, 404, map[string]any{"code": 404, "message": "文档不存在"})
				return
			}
			var suggestion map[string]any
			for _, item := range asMaps(target["suggestions"]) {
				if item["title"] == title {
					suggestion = item
					break
				}
			}
			if suggestion == nil {
				writeJSON(w, 404, map[string]any{"code": 404, "message": "建议不存在"})
				return
			}
			if patch, ok := suggestion["patch"].(map[string]any); ok {
				for key, value := range patch {
					target[key] = value
				}
			}
			scanDoc(target, asMaps(workspace["kb"]))
			today := time.Now().Format("2006-01-02")
			history, _ := workspace["history"].([]any)
			workspace["history"] = append([]any{map[string]any{"at": today, "action": "采纳", "detail": toString(target["title"]) + "：" + title}}, history...)
			writeJSON(w, 200, map[string]any{"code": 0, "message": "ok", "data": saveWorkspace(root, workspace)})
			return
		}
		if r.Method == http.MethodPost && strings.HasSuffix(r.URL.Path, "/api/dockb/docs") {
			payload, err := readJSON(r)
			if err != nil {
				writeJSON(w, 422, map[string]any{"code": 422, "message": "请求参数不正确"})
				return
			}
			title := strings.TrimSpace(toString(payload["title"]))
			docType := strings.TrimSpace(toString(payload["type"]))
			if title == "" {
				writeJSON(w, 422, map[string]any{"code": 422, "message": "请输入文档名称"})
				return
			}
			if docType == "" {
				writeJSON(w, 422, map[string]any{"code": 422, "message": "请选择类型"})
				return
			}
			docs, _ := workspace["docs"].([]any)
			workspace["docs"] = append(docs, map[string]any{"id": "DOC-02", "type": docType, "title": title, "owner": "研发效能组", "desc": toString(payload["desc"]), "updatedAt": time.Now().Format("2006-01-02"), "kb": []any{}, "sections": []any{}, "body": toString(payload["body"]), "suggestions": []any{}, "status": "review"})
			writeJSON(w, 200, map[string]any{"code": 0, "message": "ok", "data": scanAll(root, workspace)})
			return
		}
		if r.Method == http.MethodPost && strings.HasSuffix(r.URL.Path, "/api/dockb/kb/update") {
			payload, err := readJSON(r)
			if err != nil {
				writeJSON(w, 422, map[string]any{"code": 422, "message": "请求参数不正确"})
				return
			}
			kbID := strings.TrimSpace(toString(payload["id"]))
			title := strings.TrimSpace(toString(payload["title"]))
			if title == "" {
				writeJSON(w, 422, map[string]any{"code": 422, "message": "请输入知识标题"})
				return
			}
			kb, _ := workspace["kb"].([]any)
			found := false
			for _, item := range kb {
				row, _ := item.(map[string]any)
				if toString(row["id"]) == kbID {
					row["title"] = title
					row["cat"] = toString(payload["cat"])
					row["points"] = toString(payload["points"])
					row["requiredSections"] = payload["requiredSections"]
					row["requiredTerms"] = payload["requiredTerms"]
					row["forbiddenTerms"] = payload["forbiddenTerms"]
					row["appliesToTypes"] = payload["appliesToTypes"]
					found = true
				}
			}
			if !found {
				writeJSON(w, 404, map[string]any{"code": 404, "message": "知识条目不存在"})
				return
			}
			writeJSON(w, 200, map[string]any{"code": 0, "message": "ok", "data": scanAll(root, workspace)})
			return
		}
		if r.Method == http.MethodPost && strings.HasSuffix(r.URL.Path, "/api/dockb/kb/delete") {
			payload, err := readJSON(r)
			if err != nil {
				writeJSON(w, 422, map[string]any{"code": 422, "message": "请求参数不正确"})
				return
			}
			kbID := strings.TrimSpace(toString(payload["id"]))
			kb, _ := workspace["kb"].([]any)
			kept := []any{}
			found := false
			for _, item := range kb {
				row, _ := item.(map[string]any)
				if toString(row["id"]) == kbID {
					found = true
					continue
				}
				kept = append(kept, item)
			}
			if !found {
				writeJSON(w, 404, map[string]any{"code": 404, "message": "知识条目不存在"})
				return
			}
			workspace["kb"] = kept
			writeJSON(w, 200, map[string]any{"code": 0, "message": "ok", "data": scanAll(root, workspace)})
			return
		}
		if r.Method == http.MethodPost && strings.HasSuffix(r.URL.Path, "/api/dockb/kb") {
			payload, err := readJSON(r)
			if err != nil {
				writeJSON(w, 422, map[string]any{"code": 422, "message": "请求参数不正确"})
				return
			}
			title := strings.TrimSpace(toString(payload["title"]))
			if title == "" {
				writeJSON(w, 422, map[string]any{"code": 422, "message": "请输入知识标题"})
				return
			}
			kb, _ := workspace["kb"].([]any)
			workspace["kb"] = append(kb, map[string]any{"id": "KB-02", "cat": toString(payload["cat"]), "title": title, "points": toString(payload["points"]), "requiredSections": []any{}, "requiredTerms": []any{}, "forbiddenTerms": []any{}, "canonical": map[string]any{}, "appliesToTypes": []any{}})
			writeJSON(w, 200, map[string]any{"code": 0, "message": "ok", "data": scanAll(root, workspace)})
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
