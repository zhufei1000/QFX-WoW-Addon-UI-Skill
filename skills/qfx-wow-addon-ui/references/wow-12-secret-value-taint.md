# WoW 12.x Secret Value, Forbidden Object, and Taint Rules

Use this reference when fixing Retail 12.x errors involving secret values, taint, forbidden script objects, auras, unit identity, protected frames, or combat-sensitive data.

## Current verified baseline

Last verified: **2026-12-16**.

- Retail `live`: **12.1.7.71423** (interface **120107**).
- Live HEAD: `7e9910727304619bf239e9ef67f8099200880a78`.
- Retail `ptr`: the previously recorded 12.1.7.70740 preview has shipped as Live 12.1.7.71263; PTR 12.1.7.71238 (version only); PTR2 12.2.0.71509 is preview only.
- WoW Forever **1.60.1.71427** (interface **16001**) runs on the modern client, so the same secret/taint model applies; verify each API's restriction metadata against the `forever` branch rather than the Retail 12.1.7 snapshot.
- **New in Live 12.1.7** — frame strata entered the secret model: `Enum.SecretAspect` gained `FrameStrata` (30 → 31), `SimpleFrameAPI:GetFrameStrata` returns `SecretReturnsForAspect = FrameStrata`, and `SimpleFrameAPI:SetFrameStrata` moved from `SecretArguments: NotAllowed` to `AllowedWhenUntainted` with `SecretArgumentsAddAspect = FrameStrata`. Never copy a strata value off another frame; set a literal from your own config and skip when `canaccessvalue` is false.
- **New in Live 12.1.7** — `C_Intl.*` (18 functions) and `LuaLocaleContextAPI:*` (15 methods) moved from `SecretArguments: AllowedWhenTainted` to `AllowedWhenUntainted`: tainted addon code can no longer hand a secret to `FormatCurrency`, `FormatDate`, `CompareStrings`, `ParseNumber`, `SelectPlural`, `GetSortKey` and friends. Format non-secret values only.
- **New in Live 12.1.7** — `C_LossOfControl.GetActiveLossOfControlData` gained `SecretWhenLossOfControlRestricted`; `GetActiveLossOfControlDataByUnit` changed from `SecretWhenLossOfControlInfoRestricted` to the same flag. `C_UnitAuras.GetUnitAuras` argument 0 lost `NeverSecret`, so a unit token may itself be secret.
- **New in Live 12.1.7** — `SimpleScriptRegionAPI:MouseDown` / `MouseUp` / `FocusEnter` / `FocusExit` are protected and gated by `Enum.ForbiddenAspect.ScriptedInput`; `Enum.ForbiddenAspect` also gained `QueryTimerDuration`. Synthesized region input is not an addon capability; UI tests must drive real input.
- Since Live 70448, `UNIT_COMBAT` Payload field `amount` is marked `SecretValue = true`; inspecting only the event's top-level metadata misses this change. `C_Roleset.ApplyRolesetFilters` has `HasRestrictions = true` and documents that tainted callers are blocked during combat lockdown. Saving a setting and deferring its protected apply remains necessary for affected features.
- Use the machine index described in `wow-api-lookup.md` to inspect nested Payload / Fields / Returns metadata from the same pinned commit; a documentation snapshot does not replace in-game combat/taint testing.
- The 12.1 aura/forbidden-object rules below remain the Live contract under 12.1.7; the 12.1.5 → 12.1.7
  delta is itemised in `wow-12.1.5-to-12.1.7-api-migration-zhCN.md`.

For the current Live verification matrix, read `wow-12.1.0-live-api-final-zhCN.md`.
For historical 12.0.7 → 12.1 migration context, read `wow-12.0.7-to-12.1-api-migration-zhCN.md`.

## Recognize restriction errors

Treat messages like these as API/security design problems, not ordinary Lua type errors:

```text
a secret boolean value
a secret number value
execution tainted by
forbidden
```

Also treat a Lua error from an API documented with restriction metadata such as `RequiresUnitAuraAccess`, `SecretWhenUnitAuraRestricted`, or `SecretWhenUnitIdentityRestricted` as a signal to redesign the data flow rather than wrapping the same call in more guards.

## Secret values are not ordinary values

Do not:

- compare secret booleans, numbers, strings, GUIDs, IDs, or enum values;
- perform arithmetic on secret numbers;
- concatenate/format secret strings unless the API explicitly supports secret formatting for that purpose;
- store secrets in SavedVariables;
- serialize or export secrets;
- sort, count, hash, key, or classify secret data to infer its value;
- branch gameplay logic on a secret result;
- use `pcall`, error/no-error behavior, timing, frame visibility, table length, or iteration success as a side channel to infer secret information;
- copy secret values into another table/frame/object in an attempt to make them non-secret.

A secret value is intentionally unreadable addon state. The correct fix is normally to stop requiring the protected information.

## Detect and handle secrets instead of guessing

Secrecy is a runtime property of a value, not a syntax error. Detect it, then choose the rendering
path — do not discover it by letting the operation fail.

### Value and table predicates

| Function | Answers |
|---|---|
| `issecretvalue(v)` | is this value secret? |
| `canaccessvalue(v)` | may the current caller inspect it? |
| `issecrettable(t)` | is this table marked secret? |
| `canaccesstable(t)` | may the current caller index it? |

`type(secret)` still returns the real type (`"number"`, `"string"`, …). The predicate never errors;
the forbidden operation does.

### Restriction state and secret predicates

```lua
-- C_RestrictedActions: is a restriction system active right now?
C_RestrictedActions.IsAddOnRestrictionActive(restriction)
C_RestrictedActions.GetAddOnRestrictionState(restriction)
C_RestrictedActions.CheckAllowProtectedFunctions()

-- C_Secrets: will this specific query be secret?
C_Secrets.HasSecretRestrictions()
C_Secrets.ShouldUnitHealthMaxBeSecret(unit)
C_Secrets.ShouldUnitPowerBeSecret(unit, powerType)
C_Secrets.ShouldAurasBeSecret()
C_Secrets.ShouldSpellAuraBeSecret(spellID)
C_Secrets.ShouldCooldownsBeSecret()
C_Secrets.ShouldUnitComparisonBeSecret(unit1, unit2)
C_Secrets.ShouldUnitIdentityBeSecret(unit)
C_Secrets.ShouldUnitSpellCastBeSecret(unit)
```

Use these to pick a UI path *before* the guarded API returns a secret, instead of crashing into a
restriction error mid-combat.

### What tainted code may still do

- store secrets in variables, upvalues, or table values;
- pass them to Lua functions and to native APIs documented with `SecretArguments`;
- concatenate strings/numbers and call `string.format` / `string.join` / `string.concat`;
- hand them to secret-aspect-aware widget setters (`StatusBar:SetValue`, `FontString:SetText`).

Everything else — comparison, arithmetic, `#`, table keys, indexing, calling as a function — errors
immediately on tainted paths.

### Canonical guard pattern

```lua
local health, maxHealth = UnitHealth(unit), UnitHealthMax(unit)

if issecretvalue(health) or not canaccessvalue(health) then
    bar:SetMinMaxValues(0, 1)   -- unknown scale: keep the bar usable, never divide
    bar:SetValue(health)        -- the widget accepts the secret as-is
    return
end

if health <= 0 then ... end     -- normal arithmetic is safe on this path
```

### Widgets and secret aspects

A widget that accepts a secret may stamp `Enum.SecretAspect` onto the object; afterwards other calls
on that widget can start returning secrets. Query with:

```lua
widget:HasSecretValues()
widget:HasSecretAspect(Enum.SecretAspect.ObjectName)
widget:HasAnyForbiddenAspect()
```

A frame that received secret text or values must not be read back for logic. Treat `SetText(secret)`
as a one-way write.

### Do not do this

- `pcall`-wrapping a restriction error to "check whether it works": the error is deterministic for
  the current restriction state, and the wrapper hides a real combat-time failure.
- caching a secret into SavedVariables, profile strings, or an export payload;
- deriving the value through `#table`, iteration counts, frame width, timing, or error/no-error.

## Read generated restriction annotations literally

Modern generated API documentation carries security behavior in metadata. Important annotations include:

- `SecretArguments`
- `SecretReturns`
- `SecretValue`
- `ConditionalSecret`
- `ConditionalSecretContents`
- `SecretWhenUnitAuraRestricted`
- `SecretWhenAurasRestricted`
- `SecretWhenUnitIdentityRestricted`
- `SecretWhenUnitNameIdentityRestricted`
- `SecretWhenUnitComparisonRestricted`
- `SecretWhenUnitPossessionRestricted`
- `RequiresUnitAuraAccess`
- `RequiresValidUnitAuraInstance`
- `RequiresNonSecretAura`
- `RequiresComparableUnitTokens`
- `HasRestrictions`

These are part of the API contract.

For example, a returned table marked `ConditionalSecretContents = true` is not automatically safe to inspect simply because the outer table is a Lua table.

# Patch 12.1 Aura Rules

Blizzard's 12.1 design goal is to let addons customize **how filtered auras are displayed** while preventing addons from reading the underlying aura state for combat automation.

## C_UnitAuras is no longer a general-purpose combat aura database

In the current 12.1 Live generated documentation:

- `C_UnitAuras.GetAuraDataByAuraInstanceID` requires UnitAura access and is secret when UnitAura access is restricted.
- `C_UnitAuras.GetAuraDataByIndex` requires UnitAura access and is secret when restricted.
- `C_UnitAuras.GetAuraDataBySlot` requires UnitAura access and is secret when restricted.
- `C_UnitAuras.GetBuffDataByIndex` and `GetDebuffDataByIndex` carry the same restriction model.
- `C_UnitAuras.GetUnitAuras` requires UnitAura access and returns an aura table with `ConditionalSecretContents = true`.
- `C_UnitAuras.GetUnitAuraInstanceIDs` requires UnitAura access.
- `UNIT_AURA` is marked `SecretWhenAurasRestricted = true`.
- `UNIT_AURA_BLOCKED` explicitly marks `auraInstanceID` as a secret value.

Do not build combat logic by enumerating these APIs and then trying to distinguish restricted from unrestricted results.

## Spell ID/name lookup is not a bypass

Current Live APIs such as:

- `C_UnitAuras.GetUnitAuraBySpellID`
- `C_UnitAuras.GetPlayerAuraBySpellID`
- `C_UnitAuras.GetAuraDataBySpellName`

carry `RequiresNonSecretAura = true` together with aura restriction metadata.

Use them only for cases where the queried aura is legitimately exposed as non-secret. Do not use a list of spell IDs/names as a probe to discover whether secret combat auras are present.

## Prefer AuraContainer / ManagedAuraContainer for display

For an addon whose goal is to **show** buffs/debuffs:

- use the 12.1 AuraContainer/ManagedAuraContainer architecture;
- let Blizzard handle aura tracking, filtering, assignment, and refresh;
- use AuraGroups/AuraSlots and supported filters/options for presentation;
- style aura buttons only through supported initialization/configuration paths;
- do not rebuild the old `UNIT_AURA -> enumerate -> diff -> decide -> render` model for restricted contexts.

This is a display boundary, not a new way to recover AuraData.

## Aura filters changed in 12.1

Current 12.1 behavior includes:

- support for negating most filters with `!`, for example `!PLAYER`;
- `NOT_CANCELABLE` removed in favor of `!CANCELABLE`;
- `DISPELLABLE` added;
- `IMPORTANT` restored after its 12.0.7 removal;
- `RAID_PLAYER_DISPELLABLE` expanded to include helpful enemy auras that a raid member can dispel/steal.

Re-check the current filter enum/docs before hardcoding a filter set.

## SecureAuraHeaderTemplate boundary

`SecureAuraHeaderTemplate` was removed from Mainline during the 12.1 aura migration and remains relevant to Classic branches.

Rules:

- Mainline 12.1 aura displays should migrate to AuraContainers.
- Classic support must stay behind a version/client boundary.
- Do not keep Mainline code dependent on `SecureAuraHeaderTemplate` just because a Classic implementation still uses it.

## AuraContainer combat creation changed during PTR

PTR behavior changed during testing:

- an earlier PTR build intentionally rejected addon AuraContainer creation in combat;
- a later PTR build changed this and allows addons to create AuraContainers during combat.

The final 12.1 Live API/source matches the later PTR design. Do not preserve the earlier PTR workaround.

# Forbidden Script Objects and Forbidden Aspects

Patch 12.1 adds Private Script Objects, a Forbidden Partition, and Forbidden Aspects.

A **secret** aspect hides/obfuscates data. A **forbidden** aspect blocks addon access to functionality on the object.

Important 12.1 Forbidden Aspects include:

- `UntrustedScriptExecution`
- `UntrustedLayoutScriptExecution`
- `EventRegistrations`
- `AlwaysPropagateInput`
- `ScriptedInput`
- `QueryFocus`

The enum also contains additional generic restrictions such as script binding, parent-change, animation-target, and secret-aspect operations. Always inspect current generated docs when interacting with a constrained script object.

## AuraButton restrictions

Aura Buttons are deliberately designed so addon code cannot use their lifecycle as a combat-information side channel.

Do not rely on:

- `OnShow` / `OnHide` / `OnSizeChanged` callbacks to discover aura state;
- hooking AuraButton mixins to detect assignments;
- registering events on AuraButtons when forbidden;
- `IsShown` or focus/input queries to infer an aura's presence;
- reparenting AuraButtons;
- child-frame hooks that attempt to bypass the parent restrictions.

Calls through tainted code can Lua-error in restricted contexts even if similar calls worked outside combat.

## AuraContainer restrictions

AuraContainers use forbidden-object mechanics too. Their intended role is controlled presentation.

Do not install logic whose purpose is to infer hidden aura assignments from:

- child count;
- child visibility;
- layout/size changes;
- event registration;
- anchor changes;
- tooltip/focus/input behavior.

Use supported container configuration APIs only.

# Unit Identity and Comparison Restrictions

12.1 also expands secret handling beyond auras.

Current Live Unit documentation marks many identity-sensitive APIs with `SecretWhenUnitIdentityRestricted`, including examples such as:

- `UnitClass` / `UnitClassBase`
- `UnitCreatureFamily` / `UnitCreatureID` / `UnitCreatureType`
- `UnitFullName` / `UnitGUID` / `UnitNameFromGUID` / `UnitNameUnmodified`
- `UnitGroupRolesAssigned` / `UnitGroupRolesAssignedEnum`
- `UnitIsOwnerOrControllerOfUnit`
- `UnitIsPVP`
- `UnitIsRaidOfficer`
- `UnitLeadsAnyGroup`
- `UnitOwnerGUID`
- `UnitPVPName`
- `UnitPhaseReason`
- `UnitRace`
- `UnitSexBase`

This list is not exhaustive. Trust the current generated annotation on the function you are actually using.

`UnitName` has its own `SecretWhenUnitNameIdentityRestricted` rule.

`UnitIsUnit` currently has both:

- `RequiresComparableUnitTokens = true`
- `SecretWhenUnitComparisonRestricted = true`

Do not use a matrix of `UnitIsUnit` calls to identify secret units.

`UnitIsCharmed` and `UnitIsPossessed` are marked `SecretWhenUnitPossessionRestricted` in the current Live docs.

# Common Risk Areas

Be especially careful with:

- aura state and aura payloads;
- spell availability/cooldowns;
- unit identity/GUID/name/class/race/role;
- unit health/power/stats;
- interruptibility/cast state;
- action button state;
- tooltip scanning;
- frame visibility/focus/input;
- protected/forbidden frame scripts and events;
- secure attributes and protected frame mutation during combat.

# Safer Design Patterns

Prefer:

- Blizzard-provided display objects that consume restricted data internally;
- non-secret events whose payload is explicitly documented as consumable;
- static spell metadata where the addon only needs labels/icons/configuration;
- fixed cooldown timers when the timing is legitimately known from the player's own action/event path;
- cached values only when those values were originally non-secret and remain valid for the use case;
- user-configured fallback values;
- explicit preview/fake data in settings UI;
- delayed protected-frame application after combat;
- version/capability wrappers that return `nil`/unsupported rather than probing a restriction.

## Important distinction: visual customization vs combat decision logic

A 12.1 AuraContainer may allow rich visual customization without granting addon code access to the actual aura identity/state.

That means this can be valid:

```text
Blizzard tracks filtered aura -> AuraContainer displays button -> addon styles supported visual properties
```

while this design is invalid/unreliable in restricted contexts:

```text
addon reads secret aura -> identifies mechanic -> branches logic -> selects target/action/alert
```

Do not try to convert the first model back into the second through hooks or side channels.

# Testing Checklist

For any secret/taint/forbidden-object fix, test at minimum:

- login/reload with no Lua errors;
- out of combat;
- ordinary combat;
- encounter or Mythic+ combat if the feature is used there;
- PvP restricted contexts if applicable;
- target/focus/mouseover/nameplate/party/raid unit-token paths used by the addon;
- entering and leaving combat repeatedly;
- UI reload followed by `PLAYER_LOGIN` for AuraButton initialization behavior;
- taint/forbidden errors with other addons enabled if the feature touches shared Blizzard frames.

Do not mark a fix complete merely because it works on a target dummy out of combat.

# Reporting

When fixing a secret-value or forbidden-object issue, final notes should state:

- target branch/build verified;
- which API/restriction annotation caused the old design to be unsafe;
- what supported display/event/configuration path replaced it;
- whether any feature behavior was intentionally reduced because the underlying information is no longer available to addons;
- Mainline vs Classic differences if relevant;
- in-game test steps for both unrestricted and restricted contexts.

## Player position access (71423)

`RequiresPlayerPositionAccess` has failure mode `ReturnNothing`; guard `C_Navigation.GetDistance()` before numeric use and do not infer restricted player coordinates.
