-- wrk_delete.lua: DELETE /items/:id
-- Partitions ID space across wrk threads so each ID is hit exactly once.
-- Thread 0 → IDs 4,8,12,…  Thread 1 → IDs 5,9,13,…  etc. (stride = num_threads).
-- The DB is seeded with 100K rows for DELETE runs, so at ~2000 req/s × 30s
-- all ~60K requests hit unique real rows and return 204 (no 404 contamination).

local threads = {}

wrk.method = "DELETE"

-- setup() runs sequentially in the main Lua state for each worker thread.
-- Re-setting num_threads on every thread each call ensures all see the final count.
function setup(thread)
    table.insert(threads, thread)
    for i, t in ipairs(threads) do
        t:set("id", i - 1)
        t:set("num_threads", #threads)
    end
end

local counter
local step

-- init() runs in each worker thread's own Lua state after all setup() calls.
function init(args)
    local id = wrk.thread:get("id")
    step = wrk.thread:get("num_threads")
    counter = id  -- offset so first request() yields id + step
end

function request()
    counter = counter + step
    return wrk.format("DELETE", "/items/" .. counter)
end
