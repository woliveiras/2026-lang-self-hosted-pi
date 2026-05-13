-- wrk_put.lua: PUT /items/:id (update item)
-- Cycles through IDs 1-1000 (pre-populated DB rows)
local counter = 0

wrk.method = "PUT"
wrk.headers["Content-Type"] = "application/json"

request = function()
    counter = counter + 1
    local id = ((counter - 1) % 1000) + 1
    return wrk.format("PUT", "/items/" .. id, nil, '{"name":"bench-updated"}')
end
