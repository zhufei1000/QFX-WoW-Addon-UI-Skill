# WoW 12.1.5 → 12.1.7 Live API 迁移参考

把 Retail 12.1.5（Build 70783）时代的插件适配到 **12.1.7（Build 71263，Interface 120107）** 时读本文。
本文只覆盖 `live → live` 的生成文档差异；手写 FrameXML 行为、模板与 Mixin 变化需另查同 build UI 源码。

## 核实基线

| 项 | 前 | 后 |
|---|---|---|
| 分支 / 客户端 | `live` / retail | `live` / retail |
| Build | 12.1.5.70783 | **12.1.7.71263** |
| 源码提交 | `297d7aaaa736f346b3e036f38ee088eaf7f8c07f` | **`7e9910727304619bf239e9ef67f8099200880a78`** |
| Interface | 120105 | **120107** |
| 核实时间 | 2026-11-05 | **2026-12-04** |

事实来源：`Gethe/wow-ui-source` 同提交的 `version.txt` 与 `Interface/AddOns/Blizzard_APIDocumentationGenerated/`；
`[RegionalTextLocale]` 的 Live 可用性由同提交 `Blizzard_LoadLocale/Blizzard_LoadLocale.toc` 确认。

## 规模

符号总数 10503 → **10990**（+487）。diff 结果：**added 416 / removed 29 / changed 203 / 164 个文件变动**。

| 类型 | 12.1.5 | 12.1.7 | 增量 |
|---|---|---|---|
| function | 4970 | 5202 | +232 |
| event | 1784 | 1821 | +37 |
| enumeration | 856 | 910 | +54 |
| structure | 760 | 779 | +19 |
| method | 1470 | 1478 | +8 |
| constants | 60 | 69 | +9 |
| secret | 23 | 24 | +1 |
| system | 622 | 649 | +27 |

复核命令（在技能目录执行）：

```powershell
python scripts/wow_api.py diff <旧索引> <新快照> --out report.json
python scripts/wow_api.py search C_Minimap.ClearMinimapInsetInfo --exact
python scripts/wow_api.py search Enum.SecretAspect --exact
```

---

# 一、破坏性变更（必须改代码）

| 旧 | 新 | 说明 |
|---|---|---|
| `C_Minimap.ClearMinimapInsetInfo()` | `C_Minimap.ClearMinimapInsetInfo(id)` | 新增必填 `id: cstring`；小地图内嵌区插件必改 |
| `C_TransmogOutfitInfo.GetWeaponOptionsForSlot` / `SetViewedWeaponOptionForSlot` | `GetOptionsForSlot` / `SetViewedOptionForSlot` | 幻化套装槽位从"武器选项"扩成通用槽位选项 |
| `TransmogOutfitWeaponOptionInfo` / `TransmogOutfitWeaponCollectionInfo` | （删除） | 结构体整体移除 |
| `VIEWED_TRANSMOG_OUTFIT_SLOT_WEAPON_OPTION_CHANGED` | `VIEWED_TRANSMOG_OUTFIT_SLOT_OPTION_CHANGED` | 事件更名 |
| `C_SecureTransfer.GetMailInfo` / `MailInfo` | `GetMailReceiveInfo` / `GetMailSendInfo` / `TakeMailMoney` | 邮件信息拆读、收取金额独立 |
| `C_PaperDollInfo.CanCursorCanGoInSlot` | `C_PaperDollInfo.CursorCanGoInSlot` | 命名去前缀 |
| `PET_SPELL_POWER_UPDATE` | `PET_STATS_UPDATE` | 宠物属性事件合并 |
| `C_CatalogShop.ConfirmHousingPurchase` | `C_CatalogShop.ConfirmVCProductPurchase` 等 | 商城/住房下单改为 VC 商品流程 |
| `EXTERNAL_EVENT_LAUNCH_URL_FAILED` | `EXTERNAL_EVENT_LAUNCH_URL_RESULT` + `C_ExternalEventURL.CanShow` | 外部活动链接结果改为带结果事件 |
| `SECURE_TRANSFER_CONFIRM_HOUSING_PURCHASE` | `SECURE_TRANSFER_CONFIRM_TAKE_MAIL_MONEY` / `..._VC_PRODUCT_PURCHASE` | 安全交易确认事件换组 |
| `LOOT_HISTORY_UPDATE_DROP` / `_ONE_HUNDRED_ROLL` 的 `lootListID` | `lootListKey` | 字段改名，取参位置同名但语义是 key |

## 常量表改名（确实换名，不是文档挪位）

| 旧全局 | 新全局 |
|---|---|
| `PetConsts` | `PetConsts_Retail` |
| `LootConsts` | `LootConsts_Retail` |
| `LevelConstsExposed` | `LevelConstsExposed_RetailAndClassic` |
| `EditModeLayoutConsts` | `EditModeLayoutConsts_Mainline` |

新增：`ItemConsts_Mainline`、`QuestLogConstsMainlineRetail`、`TickerConsts` 等主线性/零售专属常量表。
直接按名字引用这些全局常量的插件会拿到 `nil`；改用 `Enum.*` 或做存在性判断。

## Edit Mode 枚举值位移（不要硬编码数字）

`EditModeSystem` 在中间插入 `MainActionBarEndCap`，导致 `LossOfControl` 从 26 变成 **28**；随后追加
`GroupFinder`(27)、`SwingTimer`(29)、`GamepadMainActionBar`(30)、`GamepadInfoHud`(31)。
`EditModeAccountSetting` 同理：`ShowGroupFinder`(35)、`ShowLossOfControl`(36)、`ShowSwingTimer`(37)。

其它新增：`EditModePresetLayouts.Gamepad`、`EditModePersonalResourceDisplaySetting.AllowMouseoverThrough`、
`EditModeUnitFrameSetting.UseHorizontalLayout` / `GrowDirection`、`EditModeMicroMenuSetting.EyeSize` →
`DeprecatedEyeSize`，以及新枚举 `BossFrameGrowDirection`、`EditModeSwingTimerSetting` /
`EditModeSwingTimerSystemIndices` / `EditModeSwingTimerVisibility`、`EditModeMainActionBarEndCapSetting` /
`EditModeMainActionBarEndCapSystemIndices`、`EditModeGroupFinderSetting`、`EditModeGamepadMainActionBarSetting`。
新函数：`C_EditMode.GetEditModeDefaultLayout()`。

---

# 二、Secret / taint 变更（最容易在战斗中炸）

| 位置 | 变更 | 影响 |
|---|---|---|
| `Enum.SecretAspect` | **新增 `FrameStrata`**（30 → 31） | 层叠值进入 secret 体系 |
| `SimpleFrameAPI:GetFrameStrata` | 新增 `SecretReturnsForAspect = FrameStrata` | 返回值可能是 secret，`type()`/比较/表索引都可能报错 |
| `SimpleFrameAPI:SetFrameStrata` | `SecretArguments: NotAllowed → AllowedWhenUntainted`，并 `SecretArgumentsAddAspect = FrameStrata` | 只能写自己构造的字面量层叠；从别处复制来的 secret 会传播 |
| `C_Intl.*`（18 个）与 `LuaLocaleContextAPI:*`（15 个） | `SecretArguments: AllowedWhenTainted → AllowedWhenUntainted` | 受污染（插件）代码不再能把 secret 串交给格式化/比较/排序 |
| `C_LossOfControl.GetActiveLossOfControlData` | 新增 `SecretWhenLossOfControlRestricted` | 受控期间返回值可能是 secret |
| `C_LossOfControl.GetActiveLossOfControlDataByUnit` | `SecretWhenLossOfControlInfoRestricted` → `SecretWhenLossOfControlRestricted` | 限制条件改名+收紧 |
| `C_UnitAuras.GetUnitAuras` | 参数 0 移除 `NeverSecret` | unit token 可能带 secret，aura 扫描前先判 |
| `C_ActionBar.FindAssistedCombatActionButtons` / `HasAssistedCombatActionButtons` | 新增 `SecretArguments: AllowedWhenUntainted` | 辅助战斗按钮查询受污染时不能传 secret |
| `DamageMeter.DamageMeterCombatSource[4]` / `DamageMeterCombatSpellUnitDetails[6]` | `NeverSecret` → `SecretValue` | 伤害统计字段可能变 secret，聚合/排序需先判 |
| `LFGList.LfgSearchResultData` | 新增 `voiceMode`（`LFGEntryVoiceMode`），`partyGUID` 标 `NeverSecret`，其后字段整体后移 | 按字段名取值不受影响，按序号取值会错位 |
| `Enum.ForbiddenAspect` | 新增 `QueryTimerDuration`（15 → 16） | 计时器时长查询走新的禁用面 |
| `PvpInfo.PVPScoreInfo` | 新增 `gender`，`roleAssigned` 标 `NeverSecret` | 字段后移一位 |
| `SimpleScriptRegionAPI:MouseDown/MouseUp/FocusEnter/FocusExit` | 新方法但 **`IsProtectedFunction`**，`SecretArguments: NotAllowed`，`ChecksForbiddenAspects: ForbiddenAspect.ScriptedInput` | 合成区域输入被禁用；UI 自动化必须走真实输入 |

写法建议：读取任何 Blizzard/第三方 frame 的 `GetFrameStrata()` 之前先 `canaccessvalue`；不要把它当
`string` 直接比较或存进配置；自己的窗口层叠一律用配置里的字面量字符串。

---

# 三、新增能力（按用途分类）

## UI / Frame 控件

- `SimpleScriptRegionAPI:MouseDown(button)` / `MouseUp(button)` / `FocusEnter(fromMouseMotion)` / `FocusExit()` — 受保护的合成输入入口。
- `MinimapFrameAPI:SetUsingSoftCursor(enabled)`。
- `FrameAPIModelSceneFrameActorBase:SetModelByUnitCreatureDisplayID` / `SetShowFloatingProjectedTextures` / `IsShowingFloatingProjectedTextures`。
- `C_Texture.GetBestTitleIconVersion`、`C_InputInterfaceStyle.GetCurrentStyle`、`C_VideoOptions.*` 5 个能力探测、`UIReload`、`GetGameType` / `GetGameFamily` / `PlatformIsHandheld`、`GetCursorCenterPosition` / `IsCursorVisible`。

## 动作条 / 法术 / 法术书

- `C_Flyout.*` 6 个（`GetNumFlyouts`、`GetFlyoutInfo`、`GetFlyoutSlotInfo`、`GetFlyoutTexture`、`GetFlyoutID`、`FlyoutHasSpell`）。
- `C_ActionBar.EnterActionButton` / `LeaveActionButton` / `EnableActionCombatActionRangeCheck` / `GetSpellTypeRestrictionForAction` / `SpellMatchesActionSpellTypeRestriction` / `IsHighestSpellRank` / `ShouldShowKeyring` / `GetWoWHackUltimateProgressPercent`。
- `C_Spell.GetTargetSpellID` / `PlaceTargetingSpellAtCursor` / `GetItemCooldown` / `CancelAutoRepeatSpell` / `IsActiveSpell` / `GetConfirmationPromptHideOnEscape`。
- `C_SpellBook.*` 5 个 + `C_SkillInfo.*` 8 个（技能书/法术书重构：`GetSkillLineInfo`、`GetSelectedSkill`、`Expand/CollapseSkillHeader`、`AbandonSkill` 等）。

## 单位 / 战斗数据

- `UnitHasMouseoverHighlight`、`UnitIsInInteractRange`、`UnitHasLootInteraction`、`UnitHasEffectivelyTankAura`、`UnitDefenseSkill`、`UnitResistance`、`UnitUsesAmmo`、`RegionalUniqueNamesEnabled`。
- 一大批 `PlayerScript` 战斗数值函数（`GetArmorPenetration`、`GetGlancingBlowChance`、`GetPetCritChance`、`GetManaRegenFromSpirit`、`ToggleSit` 等 22 个）。

## 背包 / 物品 / 交易

- `C_Bank.BankBagTypeAndIDToInvSlot` / `FetchMaxNumBankTabs` / `ShouldUsePlayerBagsInBank`。
- `C_Item.DeleteItem` / `ConfirmDeleteItem` / `GetWeaponEnchantInfo`。
- `C_AutoLoot.SetUseAutoLootToggle`、`C_LootFrame.TryAutoLoot`、事件 `MAIL_OPEN_ALL_CANCELED`。
- `C_TradeSkillUI.CanTradeSkillShowCraftingUI` / `HasNoReagentCost`。

## 语音

- `C_VoiceChat.GetActiveVoiceProviderID` / `SetActiveVoiceProvider` / `RestoreActiveVoiceProvider` / `IsPartyLeaderInVoiceChat`，`C_Discord.IsVoiceEnabled`，事件 `VOICE_CHAT_VOICE_PROVIDER_CHANGED`、`VOICE_CHAT_ACTIVE_VOICE_PROVIDER_CHANGED`、`VOICE_CHAT_VOICE_PROVIDERS_AVAILABLE_CHANGED`、`VOICE_CHAT_DISCORD_SETTINGS_UPDATED`。
- 语音事件 payload 类型由 `number` 改为 `VoiceChatID`；`C_VoiceChat.Login(channelType)` 新增可选参数。

## 游戏模式 / 规则 / 2026 活动

- `C_GameRules.*` 15 个（`IsHardcoreActive`、`IsSelfFoundAllowed`、`IsRewardsShopEnabled`、`GetForeverExperiencePreset`、`ShouldShowGameModeSplashScreen` 等）+ 事件 `GAME_RULES_CHANGED`、`SETTINGS_HEADER_TEXT_UPDATE`。
- `C_BlizzCon2026.*` 4 个 + `BC_26_*` 事件（冷切换特性开关）。

## 其它成组新增

`C_Traits.*` 4、`C_SpecializationInfo.*` 5、`C_GamepadUI.*` 5、`C_GamepadTargeting.*` 3、
`C_PetInfo.*` 7 + `C_StableInfo.*` 3、`C_Trainer.*` 3 + `C_ScribeUI.*` 3、`C_BattleNet.*` 7、
`C_GuildInfo.*` 4、`C_LFGListRoles.*` 3、`C_LegacySystem.*` 4、`C_CatalogShop.*` 8。

## 新事件（与 UI 关系较大的）

`GLOBAL_REGION_MOUSE_DOWN` / `GLOBAL_REGION_MOUSE_UP`（区域级输入，可做精确点击反馈）、
`SHARD_TRANSFER` / `SHARD_TRANSFER_IMMINENT` / `SHARD_TRANSFER_CANCELLED`、
`UNIT_HAPPINESS`、`UNIT_PET_TRAINING_POINTS`、`PET_ORDER_MOVE_TO_PENDING_CHANGED`、
`DIEL_CYCLE_CHANGED`、`PLAYER_PVP_FLAG_CHANGED`、`INPUT_DEVICE_INTERFACE_TRANSITION`、
`LFG_LIST_SHOW_SEARCH`、`LFG_LIST_ROLE_UPDATE`、`GAME_MODE_EXP_BAR_DATA_UPDATED`、
`ACTION_COMBAT_ACTION_RANGE_CHECK_UPDATE`、`ULTIMATE_PROGRESS_CHANGED`、`TALE_RUN_CLEAR_RESULT`、
`CHAT_MSG_COLLECTED_APPEARANCE`、`MAIL_OPEN_ALL_CANCELED`。

---

# 四、对 QFX 插件的具体动作

1. **TOC 接口号**：所有 `## Interface:` 列表补 `120107`（否则 12.1.7 客户端标记过期）。当前已装
   QFX 插件多数停在 `120105`。
2. **层叠拷贝**：`QFXMythicRankHUD/MeetingStoneIntegration.lua` 会读 `mainPanel:GetFrameStrata()` 再转发；
   `QFXWidgets` 大量 `GetFrameLevel()`/`SetFrameLevel()`。`FrameStrata` 现在可能 secret：
   改为从配置取字面量，读到 secret 时跳过而不是 `type()` 判断后再转发。
3. **小地图**：检查是否调用 `C_Minimap.ClearMinimapInsetInfo`，有则补 `id`。
4. **宠物**：直接引用 `PetConsts` 的地方改 `PetConsts_Retail` 或改用 `Enum.*`。
5. **Edit Mode 集成**：不要保存 `EditModeSystem` 的数值；一律用 `Enum.EditModeSystem.*` 名字。
6. **幻化/邮件**：若用到武器选项或 `GetMailInfo`，按上表改名。
7. **语音提示**：若接 `C_VoiceChat`，注意 payload 类型与 provider 抽象。

---

# 五、局限

- 本文是**生成文档**的合同差异，不覆盖手写 FrameXML、模板、Mixin、`Settings.*` 与部分全局函数。
  行为变化必须回到同 build UI 源码并在游戏内验证。
- `added` / `removed` 里含跨文件移动（identity 是 kind/owner/name/file）；宠物、战利品、等级、
  Edit Mode 的常量表改名已按"同名不同文"逐条核对，`Enum` 归属迁移（`AddOns` → `AddOnConstants`、
  `PetConstants` → `PetConstants_Shared`）不影响运行时 `Enum.X` 名称。
- 这是 Live 12.1.5 → Live 12.1.7 的比较；PTR/下个内部 build 的差异不代表已上线。
