-- wrk_get_one.lua: GET /items/:id (single item)
-- Cycles through IDs 1-1000 (pre-populated DB rows)
wrk.method = "GET"

local counter = 0

request = function()
    counter = counter + 1
    local id = ((counter - 1) % 1000) + 1
    return wrk.format("GET", "/items/" .. id)
end
