-- wrk_delete.lua: DELETE /items/:id
-- Partitions ID space across wrk threads so each ID is hit exactly once.
-- Thread 0 → IDs 1,5,9,…  Thread 1 → IDs 2,6,10,…  etc. (stride = STEP).
-- STEP must equal the wrk -t value (benchmark.py _WRK_THREADS = 4).
-- The DB is seeded with 100K rows; at ~1600 req/s × 30s ≈ 48K requests,
-- max ID ≈ 48K, well within the 100K seed range.
local STEP = 4

local threads = {}
local counter

wrk.method = "DELETE"

function setup(thread)
    table.insert(threads, thread)
    thread:set("id", #threads - 1)  -- set ONLY this thread, once
end

function init(args)
    counter = wrk.thread:get("id")  -- 0, 1, 2, or 3
end

function request()
    counter = counter + STEP
    return wrk.format("DELETE", "/items/" .. counter)
end
