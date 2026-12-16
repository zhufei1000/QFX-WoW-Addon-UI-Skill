# WoW API update 2026-12-16

Pinned snapshots (generated docs only, not runtime permission guarantees):

| Client / branch | Build | Commit | Files | Symbols |
|---|---|---|---:|---:|
| retail / live | 12.1.7.71423 | ff5f9e75ada8a1114ee161bf83b6ae7dcf80dd32 | 651 | 10992 |
| forever / forever | 1.60.1.71427 | 28a0b3411eda620d36866662e04400b8d27cdd2f | 644 | 10904 |
| retail / ptr2 | 12.2.0.71509 | f12160a6075f3cb1620c0b7ec8fc22aa547398fa | 657 | 11153 |

## Retail Live 71263 -> 71423

added: 2, removed: 0, changed: 2, files_changed: 4.
- added: RequiresPlayerPositionAccess (precondition)
- added: UnitPredicates (system)
- changed: CatalogShopConsts (constants); Values[5].Name, Values[5].Type, Values[5].Value, Values[6]
- changed: C_Navigation.GetDistance (function); RequiresPlayerPositionAccess

## Retail Live 71423 vs PTR2 71509 (preview only)

added: 209, removed: 48, changed: 125, files_changed: 87.

- `C_Navigation.GetDistance`: `RequiresPlayerPositionAccess`; may return no values, even though the declared number is non-nilable when returned.
- Forever is a separate client family; no cross-family diff is presented as a migration.
- PTR2 changes are not Live contracts. Use the bundled preview index and compare command for full symbol details.
- `AddAuraSound` Live signature unchanged; no newly verified TTS/image/text support.
