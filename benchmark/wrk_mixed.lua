-- wrk_mixed.lua: realistic read-heavy CRUD mix in a single wrk window.
--
-- Mix (matches the analytic weights used in the paper's weighted aggregate):
--   GET  /items        30%
--   GET  /items/:id    35%
--   POST /items        15%
--   PUT  /items/:id    10%
--   DELETE /items/:id  10%
--
-- IDs cycle 1..1000 for GET/PUT (matches DEFAULT_SEED_ROWS).
-- DELETE partitions IDs across threads (stride = STEP) starting at 1000+
-- to avoid colliding with the read-only seed range, then walks upward into
-- the 100K row seed used when the harness pre-seeds for mixed runs.
--
-- The harness MUST seed the DB to 100K rows before this script runs
-- (handled by reseed_db("mixed") in benchmark.py).

local STEP = 4
local READ_BASE = 1000        -- IDs 1..1000 are the stable read pool
local DELETE_BASE = 1000      -- DELETE walks 1001, 1005, 1009, ...

local delete_counter
local rw_counter = 0

wrk.headers["Content-Type"] = "application/json"

local threads = {}
function setup(thread)
    table.insert(threads, thread)
    thread:set("tid", #threads - 1)
end

function init(args)
    local tid = wrk.thread:get("tid")
    delete_counter = DELETE_BASE + tid  -- thread 0 → 1000, 1 → 1001, etc.
    math.randomseed(0xC0FFEE + tid)
end

function request()
    rw_counter = rw_counter + 1
    local r = math.random() * 100

    if r < 30 then
        -- GET list
        return wrk.format("GET", "/items")
    elseif r < 65 then
        -- GET one
        local id = ((rw_counter - 1) % READ_BASE) + 1
        return wrk.format("GET", "/items/" .. id)
    elseif r < 80 then
        -- POST
        return wrk.format("POST", "/items", nil, '{"name":"bench-mixed"}')
    elseif r < 90 then
        -- PUT
        local id = ((rw_counter - 1) % READ_BASE) + 1
        return wrk.format("PUT", "/items/" .. id, nil, '{"name":"bench-updated"}')
    else
        -- DELETE (partitioned per thread)
        delete_counter = delete_counter + STEP
        return wrk.format("DELETE", "/items/" .. delete_counter)
    end
end
