using System.Text.Json;
using System.Text.Json.Serialization;
using Microsoft.Data.Sqlite;

// ── Configuration ──────────────────────────────────────────────────────────

var port   = Environment.GetEnvironmentVariable("PORT")    ?? "8080";
var dbPath = Environment.GetEnvironmentVariable("DB_PATH") ?? "../../data/benchmark.db";

// Heap profiling: enabled only when PROFILE_HEAP=1. Off by default so the
// MapGet hot path is untouched in normal benchmark runs.
var heapProfileEnabled = Environment.GetEnvironmentVariable("PROFILE_HEAP") == "1";
var heapProfileDir = Environment.GetEnvironmentVariable("HEAP_PROFILE_DIR") ?? "/tmp";

// ── Database setup ─────────────────────────────────────────────────────────
// Run schema init once at startup with a dedicated connection, then close it.
// Each request opens its own connection — SqliteConnection is not thread-safe.
InitSchema(dbPath);

// ── App setup ──────────────────────────────────────────────────────────────

var builder = WebApplication.CreateSlimBuilder(args);
// UseUrls is only set programmatically when ASPNETCORE_URLS is not present,
// allowing the env var to take precedence for deployment flexibility.
if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable("ASPNETCORE_URLS")))
    builder.WebHost.UseUrls($"http://0.0.0.0:{port}");

var app = builder.Build();

// ── Routes ─────────────────────────────────────────────────────────────────

// GET /items
app.MapGet("/items", () =>
{
    using var conn = OpenDb(dbPath);
    var items = new List<Item>();
    using var cmd = conn.CreateCommand();
    cmd.CommandText = "SELECT id, name, created_at FROM items ORDER BY id ASC";
    using var reader = cmd.ExecuteReader();
    while (reader.Read())
        items.Add(new Item(reader.GetInt64(0), reader.GetString(1), reader.GetString(2)));
    return Results.Json(items, AppJsonContext.Default.ListItem);
});

// GET /items/{id}
app.MapGet("/items/{id:long}", (long id) =>
{
    using var conn = OpenDb(dbPath);
    using var cmd = conn.CreateCommand();
    cmd.CommandText = "SELECT id, name, created_at FROM items WHERE id = $id";
    cmd.Parameters.AddWithValue("$id", id);
    using var reader = cmd.ExecuteReader();
    if (!reader.Read())
        return Results.Json(new ErrorBody("not found"), AppJsonContext.Default.ErrorBody, statusCode: 404);
    return Results.Json(new Item(reader.GetInt64(0), reader.GetString(1), reader.GetString(2)),
        AppJsonContext.Default.Item);
});

// POST /items
app.MapPost("/items", async (HttpRequest request) =>
{
    CreateItemRequest? body;
    try { body = await request.ReadFromJsonAsync(AppJsonContext.Default.CreateItemRequest); }
    catch { body = null; }

    var name = body?.Name?.Trim();
    if (string.IsNullOrEmpty(name))
        return Results.Json(new ErrorBody("name is required"), AppJsonContext.Default.ErrorBody, statusCode: 400);

    var createdAt = DateTime.UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ");
    using var conn = OpenDb(dbPath);
    using var cmd = conn.CreateCommand();
    cmd.CommandText = "INSERT INTO items (name, created_at) VALUES ($name, $ca); SELECT last_insert_rowid()";
    cmd.Parameters.AddWithValue("$name", name);
    cmd.Parameters.AddWithValue("$ca", createdAt);
    var id = (long)(cmd.ExecuteScalar() ?? 0L);
    return Results.Json(new Item(id, name, createdAt), AppJsonContext.Default.Item, statusCode: 201);
});

// DELETE /items/{id}
app.MapDelete("/items/{id:long}", (long id) =>
{
    using var conn = OpenDb(dbPath);
    using var cmd = conn.CreateCommand();
    cmd.CommandText = "DELETE FROM items WHERE id = $id";
    cmd.Parameters.AddWithValue("$id", id);
    var rows = cmd.ExecuteNonQuery();
    if (rows == 0)
        return Results.Json(new ErrorBody("not found"), AppJsonContext.Default.ErrorBody, statusCode: 404);
    return Results.NoContent();
});

// PUT /items/{id}
app.MapPut("/items/{id:long}", async (long id, HttpRequest request) =>
{
    CreateItemRequest? body;
    try { body = await request.ReadFromJsonAsync(AppJsonContext.Default.CreateItemRequest); }
    catch { body = null; }

    var name = body?.Name?.Trim();
    if (string.IsNullOrEmpty(name))
        return Results.Json(new ErrorBody("name is required"), AppJsonContext.Default.ErrorBody, statusCode: 400);

    using var conn = OpenDb(dbPath);
    using var upd = conn.CreateCommand();
    upd.CommandText = "UPDATE items SET name = $name WHERE id = $id";
    upd.Parameters.AddWithValue("$name", name);
    upd.Parameters.AddWithValue("$id", id);
    var rows = upd.ExecuteNonQuery();
    if (rows == 0)
        return Results.Json(new ErrorBody("not found"), AppJsonContext.Default.ErrorBody, statusCode: 404);

    using var sel = conn.CreateCommand();
    sel.CommandText = "SELECT id, name, created_at FROM items WHERE id = $id";
    sel.Parameters.AddWithValue("$id", id);
    using var reader = sel.ExecuteReader();
    reader.Read();
    return Results.Json(new Item(reader.GetInt64(0), reader.GetString(1), reader.GetString(2)),
        AppJsonContext.Default.Item);
});

// GET /debug/heap — dump GC memory info (only when PROFILE_HEAP=1).
// Uses GC.GetGCMemoryInfo() which is AOT-safe and requires no extra packages.
if (heapProfileEnabled)
{
    app.MapGet("/debug/heap", () =>
    {
        var ts = DateTime.UtcNow.ToString("yyyyMMddTHHmmssZ");
        var path = System.IO.Path.Combine(heapProfileDir,
            $"dotnet-{Environment.ProcessId}-{ts}.json");
        GC.Collect();
        GC.WaitForPendingFinalizers();
        var info = GC.GetGCMemoryInfo();
        var dump = new GcHeapDump(
            Language: "dotnet",
            Pid: Environment.ProcessId,
            TotalCommittedBytes: info.TotalCommittedBytes,
            HeapSizeBytes: info.HeapSizeBytes,
            FragmentedBytes: info.FragmentedBytes,
            HighMemoryLoadThresholdBytes: info.HighMemoryLoadThresholdBytes,
            MemoryLoadBytes: info.MemoryLoadBytes,
            TotalAvailableMemoryBytes: info.TotalAvailableMemoryBytes,
            PauseTimePercentage: info.PauseTimePercentage,
            FinalizationPendingCount: info.FinalizationPendingCount,
            Generation: info.Generation,
            PinnedObjectsCount: info.PinnedObjectsCount,
            Compacted: info.Compacted,
            Concurrent: info.Concurrent,
            TotalAllocatedBytes: GC.GetTotalAllocatedBytes(precise: false),
            CollectionCounts: new long[] { GC.CollectionCount(0), GC.CollectionCount(1), GC.CollectionCount(2) }
        );
        var json = JsonSerializer.Serialize(dump, AppJsonContext.Default.GcHeapDump);
        System.IO.File.WriteAllText(path, json);
        return Results.Json(new HeapResult(path, "dotnet"), AppJsonContext.Default.HeapResult);
    });
    Console.WriteLine($"heap profiling enabled (dir={heapProfileDir})");
}

app.Run();

// ── Helpers ────────────────────────────────────────────────────────────────
static SqliteConnection OpenDb(string path)
{
    var conn = new SqliteConnection($"Data Source={path}");
    conn.Open();
    // busy_timeout is per-connection in SQLite — must be set on every new connection.
    using var bt = conn.CreateCommand();
    bt.CommandText = "PRAGMA busy_timeout=5000";
    bt.ExecuteNonQuery();
    return conn;
}

static void InitSchema(string path)
{
    using var conn = new SqliteConnection($"Data Source={path}");
    conn.Open();
    using var wal = conn.CreateCommand();
    wal.CommandText = "PRAGMA journal_mode=WAL";
    wal.ExecuteNonQuery();
    using var bt = conn.CreateCommand();
    bt.CommandText = "PRAGMA busy_timeout=5000";
    bt.ExecuteNonQuery();
    using var cmd = conn.CreateCommand();
    cmd.CommandText = """
        CREATE TABLE IF NOT EXISTS items (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT    NOT NULL,
            created_at TEXT    NOT NULL
        )
        """;
    cmd.ExecuteNonQuery();
}

// ── Models ─────────────────────────────────────────────────────────────────

record Item(
    [property: JsonPropertyName("id")]         long   Id,
    [property: JsonPropertyName("name")]       string Name,
    [property: JsonPropertyName("created_at")] string CreatedAt
);

record ErrorBody(
    [property: JsonPropertyName("error")] string Error
);

record CreateItemRequest(
    [property: JsonPropertyName("name")] string? Name
);

record HeapResult(
    [property: JsonPropertyName("path")]     string Path,
    [property: JsonPropertyName("language")] string Language
);

record GcHeapDump(
    [property: JsonPropertyName("language")]                     string Language,
    [property: JsonPropertyName("pid")]                          int    Pid,
    [property: JsonPropertyName("total_committed_bytes")]        long   TotalCommittedBytes,
    [property: JsonPropertyName("heap_size_bytes")]              long   HeapSizeBytes,
    [property: JsonPropertyName("fragmented_bytes")]             long   FragmentedBytes,
    [property: JsonPropertyName("high_memory_load_threshold")]   long   HighMemoryLoadThresholdBytes,
    [property: JsonPropertyName("memory_load_bytes")]            long   MemoryLoadBytes,
    [property: JsonPropertyName("total_available_memory_bytes")] long   TotalAvailableMemoryBytes,
    [property: JsonPropertyName("pause_time_percentage")]        double PauseTimePercentage,
    [property: JsonPropertyName("finalization_pending_count")]   long   FinalizationPendingCount,
    [property: JsonPropertyName("generation")]                   int    Generation,
    [property: JsonPropertyName("pinned_objects_count")]         long   PinnedObjectsCount,
    [property: JsonPropertyName("compacted")]                    bool   Compacted,
    [property: JsonPropertyName("concurrent")]                   bool   Concurrent,
    [property: JsonPropertyName("total_allocated_bytes")]        long   TotalAllocatedBytes,
    [property: JsonPropertyName("collection_counts_gen0_gen1_gen2")] long[] CollectionCounts
);

// ── JSON source generation for AOT compatibility ───────────────────────────

[JsonSerializable(typeof(Item))]
[JsonSerializable(typeof(List<Item>))]
[JsonSerializable(typeof(ErrorBody))]
[JsonSerializable(typeof(CreateItemRequest))]
[JsonSerializable(typeof(HeapResult))]
[JsonSerializable(typeof(GcHeapDump))]
internal partial class AppJsonContext : JsonSerializerContext { }
