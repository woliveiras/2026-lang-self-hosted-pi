-- wrk_delete.lua: DELETE /items/:id
-- Cycles through IDs 1-1000 (pre-populated DB rows).
-- After 1000 deletes the remaining requests get 404s;
-- the benchmark harness records error counts per run.
local counter = 0

wrk.method = "DELETE"

request = function()
    counter = counter + 1
    local id = ((counter - 1) % 1000) + 1
    return wrk.format("DELETE", "/items/" .. id)
end
