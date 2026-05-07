# 0008 — Plan: Server .NET

## Overview

Implement the full API contract (spec 0002) in C# using ASP.NET Core 10 Minimal APIs,
Kestrel, Microsoft.Data.Sqlite, and Native AOT compilation.

## Implementation order

1. `Server.csproj` — project file with AOT settings and NuGet reference
2. `Program.cs` — Minimal API endpoints, DB init, env config, JSON source generation

## Notes

- `[JsonSerializable]` source generation required for Native AOT (no runtime reflection)
- `PublishAot=true` + `InvariantGlobalization=true` per spec
- Local `dotnet run` works without AOT; cross-compile `linux-arm64` requires CI
