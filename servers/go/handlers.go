package main

import (
	"database/sql"
	"encoding/json"
	"errors"
	"net/http"
	"strconv"
	"strings"
	"time"
)

type Item struct {
	ID        int64  `json:"id"`
	Name      string `json:"name"`
	CreatedAt string `json:"created_at"`
}

type errorResponse struct {
	Error string `json:"error"`
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	json.NewEncoder(w).Encode(v) //nolint:errcheck
}

func writeError(w http.ResponseWriter, status int, msg string) {
	writeJSON(w, status, errorResponse{Error: msg})
}

// idFromPath extracts the trailing integer segment from a URL path.
// e.g. "/items/42" → 42
func idFromPath(path string) (int64, bool) {
	parts := strings.Split(strings.TrimRight(path, "/"), "/")
	if len(parts) == 0 {
		return 0, false
	}
	id, err := strconv.ParseInt(parts[len(parts)-1], 10, 64)
	if err != nil {
		return 0, false
	}
	return id, true
}

// GET /items
func handleListItems(db *sql.DB) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		rows, err := db.QueryContext(r.Context(),
			"SELECT id, name, created_at FROM items ORDER BY id ASC")
		if err != nil {
			writeError(w, http.StatusInternalServerError, "query failed")
			return
		}
		defer rows.Close()

		items := []Item{}
		for rows.Next() {
			var it Item
			if err := rows.Scan(&it.ID, &it.Name, &it.CreatedAt); err != nil {
				writeError(w, http.StatusInternalServerError, "scan failed")
				return
			}
			items = append(items, it)
		}
		writeJSON(w, http.StatusOK, items)
	}
}

// GET /items/:id
func handleGetItem(db *sql.DB) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		id, ok := idFromPath(r.URL.Path)
		if !ok {
			writeError(w, http.StatusBadRequest, "invalid id")
			return
		}
		var it Item
		err := db.QueryRowContext(r.Context(),
			"SELECT id, name, created_at FROM items WHERE id = ?", id).
			Scan(&it.ID, &it.Name, &it.CreatedAt)
		if errors.Is(err, sql.ErrNoRows) {
			writeError(w, http.StatusNotFound, "not found")
			return
		}
		if err != nil {
			writeError(w, http.StatusInternalServerError, "query failed")
			return
		}
		writeJSON(w, http.StatusOK, it)
	}
}

// POST /items
func handleCreateItem(db *sql.DB) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		var body struct {
			Name string `json:"name"`
		}
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil || strings.TrimSpace(body.Name) == "" {
			writeError(w, http.StatusBadRequest, "name is required")
			return
		}

		createdAt := time.Now().UTC().Format(time.RFC3339)
		res, err := db.ExecContext(r.Context(),
			"INSERT INTO items (name, created_at) VALUES (?, ?)", body.Name, createdAt)
		if err != nil {
			writeError(w, http.StatusInternalServerError, "insert failed")
			return
		}
		id, _ := res.LastInsertId()
		writeJSON(w, http.StatusCreated, Item{ID: id, Name: body.Name, CreatedAt: createdAt})
	}
}

// DELETE /items/:id
func handleDeleteItem(db *sql.DB) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		id, ok := idFromPath(r.URL.Path)
		if !ok {
			writeError(w, http.StatusBadRequest, "invalid id")
			return
		}
		res, err := db.ExecContext(r.Context(),
			"DELETE FROM items WHERE id = ?", id)
		if err != nil {
			writeError(w, http.StatusInternalServerError, "delete failed")
			return
		}
		n, _ := res.RowsAffected()
		if n == 0 {
			writeError(w, http.StatusNotFound, "not found")
			return
		}
		w.WriteHeader(http.StatusNoContent)
	}
}

// PUT /items/:id
func handleUpdateItem(db *sql.DB) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		id, ok := idFromPath(r.URL.Path)
		if !ok {
			writeError(w, http.StatusBadRequest, "invalid id")
			return
		}
		var body struct {
			Name string `json:"name"`
		}
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil || strings.TrimSpace(body.Name) == "" {
			writeError(w, http.StatusBadRequest, "name is required")
			return
		}

		res, err := db.ExecContext(r.Context(),
			"UPDATE items SET name = ? WHERE id = ?", body.Name, id)
		if err != nil {
			writeError(w, http.StatusInternalServerError, "update failed")
			return
		}
		n, _ := res.RowsAffected()
		if n == 0 {
			writeError(w, http.StatusNotFound, "not found")
			return
		}

		var it Item
		err = db.QueryRowContext(r.Context(),
			"SELECT id, name, created_at FROM items WHERE id = ?", id).
			Scan(&it.ID, &it.Name, &it.CreatedAt)
		if err != nil {
			writeError(w, http.StatusInternalServerError, "query failed")
			return
		}
		writeJSON(w, http.StatusOK, it)
	}
}
