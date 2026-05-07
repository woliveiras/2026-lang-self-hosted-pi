---
number: "0008"
slug: server-dotnet
status: Draft
created: 2026-05-07
updated: 2026-05-07
owner: "@woliveiras"
depends_on: ["0001", "0002", "0003"]
blocks: ["0009"]
---

# 0008 — Server: .NET

## Contexto

.NET is one of the five languages under study. .NET 10 is the current long-term support
(LTS) release as of November 2025. The Kestrel HTTP server built into ASP.NET Core is
known for high throughput and low latency, making .NET a serious competitor to Go and
Rust for server-side workloads.

.NET 10 Minimal API style is used because it reduces framework overhead compared to
full MVC and produces smaller binaries. Published with `PublishAot=true` (Native AOT),
which eliminates the JIT compiler at runtime, reducing startup time, peak RAM, and
binary size — all critical metrics for edge hardware.

## Objetivo

Implement the full API contract (spec 0002) in C# using ASP.NET Core 10 Minimal APIs,
Kestrel as the HTTP server, `Microsoft.Data.Sqlite` for SQLite access, and
`PublishAot=true` for Native AOT compilation.

## Não-objetivos

- Using the full MVC framework or Razor
- Entity Framework Core (plain SQL via `Microsoft.Data.Sqlite` is used)
- Multiple deployment modes; only Native AOT self-contained arm64 binary
- Standard JIT-compiled publish (see study design for rationale on choosing AOT)

## Requisitos funcionais

| ID | Requisito |
|---|---|
| RF1 | HTTP server using ASP.NET Core 10 Minimal APIs with Kestrel |
| RF2 | SQLite access via `Microsoft.Data.Sqlite` (latest compatible with .NET 10) |
| RF3 | Published as a Native AOT self-contained binary targeting `linux-arm64` (`PublishAot=true`) |
| RF4 | All four endpoints from spec 0002 implemented |
| RF5 | `PORT` and `DB_PATH` env vars respected (spec 0002 RF4, RF5) |
| RF6 | Single process (no IIS hosting, no multi-instance config) |
| RF7 | `*.csproj` targets `net10.0` |
| RF8 | JSON serialization uses source generation (`[JsonSerializable]`) — required for AOT compatibility (no runtime reflection) |

## Contratos

### Module layout

```
servers/dotnet/
├── Server.csproj
├── Program.cs          # Minimal API app + Kestrel startup
└── publish/            # gitignored — output of dotnet publish
```

### Build command (in Makefile)

```makefile
build-dotnet:
	cd servers/dotnet && dotnet publish -c Release \
		-r linux-arm64 --self-contained true \
		-p:PublishAot=true \
		-o publish
```

### Key dependency (`Server.csproj`)

```xml
<PropertyGroup>
  <TargetFramework>net10.0</TargetFramework>
  <PublishAot>true</PublishAot>
  <InvariantGlobalization>true</InvariantGlobalization>
</PropertyGroup>

<PackageReference Include="Microsoft.Data.Sqlite" Version="9.*" />
```

> Note: `<InvariantGlobalization>true</InvariantGlobalization>` is required for AOT
> to avoid pulling in ICU native libraries. `Microsoft.Data.Sqlite` 9.x is compatible
> with .NET 10 and Native AOT.

### Environment variables

| Variable | Default |
|---|---|
| `PORT` | `8080` |
| `DB_PATH` | `../../data/benchmark.db` |

ASP.NET Core reads `PORT` via `ASPNETCORE_URLS=http://0.0.0.0:$PORT` or directly
with `builder.WebHost.UseUrls($"http://0.0.0.0:{port}")`.

## Critérios de aceite

All ACs from spec 0002 apply. Additional .NET-specific ACs:

- [ ] AC1: `dotnet publish -r linux-arm64 -p:PublishAot=true` exits 0
- [ ] AC2: `file publish/Server` reports `ELF 64-bit LSB executable, ARM aarch64`
- [ ] AC3: Binary size is under 30 MB (Native AOT eliminates the embedded runtime; typical AOT size for a minimal API is 10–25 MB)
- [ ] AC4: Server starts and is ready to accept connections within 1 second
- [ ] AC5: All spec 0002 ACs pass when tested against this binary

## Riscos

| Risco | Probabilidade | Impacto | Mitigação |
|---|---|---|---|
| `mise` .NET plugin does not support `linux/arm64` for the Pi itself | Média | Médio | Use `dotnet-install.sh` directly on the Pi; document in README |
| AOT compilation fails due to incompatible NuGet dependency | Média | Alto | `Microsoft.Data.Sqlite` is AOT-compatible; test AOT build in CI first; fallback: add `<PublishAot>false</PublishAot>` override |
| Runtime reflection in JSON serialization breaks AOT | Média | Alto | Use `[JsonSerializable]` source generation for all response types (RF8); validate with `dotnet publish` warnings as errors |
| `Microsoft.Data.Sqlite` conflicts with native `SQLitePCLRaw` bundled version | Baixa | Médio | Use the default NuGet bundle; add `SQLitePCLRaw.bundle_e_sqlite3` if needed |
