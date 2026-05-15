-- wrk_delete.lua: DELETE /items/:id
-- Uses sequential IDs (1, 2, 3, …) without cycling.
-- The DB is seeded with 100K rows for DELETE runs, so at ~2000 req/s × 30s
-- all ~60K requests hit real rows and return 204 (no 404 contamination).
local counter = 0

wrk.method = "DELETE"

request = function()
    counter = counter + 1
    return wrk.format("DELETE", "/items/" .. counter)
end
