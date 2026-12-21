# STORY OF SEASONS: Grand Bazaar 存档修改器

> **sos-grand-bazaar-save-editor** — 面向《牧场物语 来吧！风之繁华集市》（STORY OF SEASONS: Grand Bazaar，2025 重制版）的存档解析与可视化修改工具。

使用 Python + Flet 构建，可直接读取游戏存档文件、解析内部压缩/加密数据，修改后重新编码写回。包含玩家数据、物品背包、工具升级、NPC 好感、动物、畜舍与马匹、小矮人精灵、农田与作物、场景物件、配方收集、节日活动、商店与集市、系统设置等编辑页面。

> 本项目为个人学习性质的第三方工具，与 Marvelous / XSEED / Nintendo 无任何关联。

---

## 功能特性

每个存档槽包含 17 个页签：

| 页签 | 主要修改内容 |
|---|---|
| 基础信息 | 玩家/牧场/集市名称、金钱、快乐点数、体力、生日、性别、世界种子、游玩时间、集市数据、水壶当前水量 |
| 背包 / 仓库 / 工具栏 / 装饰仓库 / 摊位仓库 | 物品列表编辑、物品选择器（ID/中文/全拼/首字母/模糊拼音）、快捷设置、勾选批量设置 |
| 工具升级 | `ToolSaveDatas` 中工具 `Id`、`Level`（强化等级） |
| NPC 好感 | 29 位角色好感点数、礼物/对话统计、婚约/结婚对象 |
| 动物 | 农场动物与宠物：亲密度、心情、健康度、成长/怀孕、训练点数等 |
| 畜舍与马匹 | 畜舍饲料槽、自动喂食/喂食状态、产品容器；`RideableAnimalData` 标量参数 |
| 小矮人精灵 | 五位 Nature Sprites 的 `CoroMissionData.MissionExp` 等级/经验进度 |
| 农田与环境 | 地下室四季太阳石、扩建标志位、田地强化/花坛、蘑菇原木、花盆 |
| 田地与作物 | `FieldId=1` 主农田 9×6=54 格：浇水/施肥、作物 ID、阶段、品质/产量加成等 |
| 场景物件 | `GeneralObjectSaveData` 物件属性编辑、筛选与删除 |
| 配方与收藏 | 料理/风车配方列表、展示架 9 格、品牌列表、称号与成就 |
| 节日活动 | 22 个节日/比赛的参加次数、状态、得分、搭档 |
| 商店与集市 | 摊位升级、奖励槽、限量商品已购数、抽奖状态 |

外层还提供：**SlotSystem 选项**、**System 设置** 与 **高级 JSON** 编辑。

### 存档与基础信息
- 支持 `Data0` / `Data1` / `Data2` / `Data3` 多存档读取与切换
- 支持 `SlotSystem0`~`SlotSystem3` 与 `System` 配置文件
- 玩家名、牧场名、集市店名、金钱、快乐点数、游玩时间、体力/上限、生日、性别、世界种子、单日记录等
- `BazaarSaveData`：发展等级、销售额、评价销售额、声望、最高售价、奖励槽等
- `ToolData.WateringPotInnerCapacity`：水壶当前水量（上限随水壶等级 80~200）
- 写盘前自动备份到 `~/SOS_GrandBazaar_SaveBackups/<时间戳>/`，采用临时文件 + 原子替换，并在编码后自动解码自检

### 物品栏
- 支持 5 个列表：背包 `BagItemSaveData`、仓库 `HouseStorageSaveData`、工具栏 `BagToolSaveData`、集市装饰仓库 `BazaarCustomPartsStorageSaveData`、集市摊位仓库 `DeckStorageSaveData`
- 搜索支持 ID、中文名、全拼、拼音首字母和拼音模糊子序列（如 `caomei`、`cm`、`cmzz`），并支持按 ID 升序双列展示
- 编辑数量、品质、新鲜度、包装，支持清空槽位、显示空槽位、放入第一个空槽
- 快捷按钮：数量设 99、品质设 100、新鲜度设 100 / -1
- 列表勾选 + 全选当前有物品槽位：批量设置数量（默认 99）、新鲜度（默认 -1）、品质（默认 100）
- 物品名称来自 `item_data.py`，拼音索引由 `pypinyin` 生成

### 工具升级 (`ToolSaveDatas`)
- `ToolSaveDatas[].SaveData` 已解码为 `{Id, ToolType, Level}`
- 可编辑工具物品 ID 与强化等级，实时显示对应工具名称
- 修改后仅重新编码被改动的工具数据块

### NPC、动物、畜舍与马匹
- **NPC 好感**：列表 + 搜索/筛选 + 详情面板，编辑 `Point`、`PresentCount`、`FestivalPresentCount`、`TotalPresentCount`、`TalkCount`、`CapDayTick`；支持 `PartnerCharaId` / `FianceCharaId`
- **动物**：农场动物与宠物统一列表，编辑亲密度、心情、健康度、成长天数、怀孕状态、训练点数
- **畜舍 `FarmAnimalData.Barns`**：按畜舍编辑饲料槽 `FeedCount`、`ExistAutoFeeding` / `ExecutedMorningFeed` / `ExecutedNigheFeed`、`ProductEggContainers`（`ItemId` / `Count` / `Quality`）；列表显示 FacilityId、区域、动物数、饲料合计
- **马匹 `RideableAnimalData.Parameters`**：通用编辑器，自动显示参数中的整数/浮点/布尔标量字段；当前测试存档无马匹数据时显示空状态

### 小矮人精灵
- 修改 `CoroMissionData.MissionExp` 索引 1~5 的等级/经验进度
- 映射：1 Ivy 卡卡波乐（采集物）、2 Finley 奇奇波乐（鱼）、3 Penny 可可波乐（昆虫/小动物）、4 Honey 库库波乐（蜂蜜）、5 Webby 凯凯波乐（蘑菇）
- 卡片显示当前数值、捐赠分类与本阶段加成道具（只读名称）；高级区可查看索引 0
- 数值越大等级越高，游戏内最高 Lv.50；JSON 不单独存 Lv 字段

### 农田与环境
- `BasementData`：春/夏/秋/冬太阳石开关
- `ExpansionData`：扩建/解锁标志位（高级折叠区）
- `ReinForceData`：田地强化与养蜂场花坛状态
- `MushroomData`：蘑菇原木菌种、生长阶段、阶段天数、产出品质、可疑蘑菇
- `FlowerPotData`：花盆物品与名称预览

### 田地与作物
已逆向解析 `FieldSaveDatas` 中的对象字节数组：

```
blob = LE32(seed) + XOR(raw_deflate(json_utf8), MT19937(seed) 低字节流)
```

可编辑 `FieldId=1` 主农田的 54 格：
- **田地状态 `RidgeObjectSaveData`**：是否浇水、是否施肥、肥料加成、注销日、上次浇水时间戳（只读）
- **作物 `CropObjectSaveData`**：`CropId`、`GrowthLevel`、`HP`、`Waters`、`WateringCount`、`SeedCropId`、`SeedQuality`、`RepeatCount`、`RotType`、`RandomValue`、`IrregularProb`、`FertilizerBonus`、`QualityValueBonus`、`QuantityBonus`、`SavedQualityValueBonus`
- 列表显示位置、作物名/ID、阶段、浇水/施肥、水分；支持只筛选未浇水/未施肥
- 快捷操作：全部浇水、全部施肥
- 作物物品选择器、`SeedCropId` 一键同步、切换格子自动应用修改

> 未修改的 Crop/Ridge 数据块保持原始字节不变，仅重新编码被改动的数据块。

### 场景物件 (`GeneralObjectSaveData`)
- 支持查看/编辑 `FieldId=1 / 20001 / 20301 / 30101` 等包含物件的区域（同样使用内部 blob 编码）
- 按区域切换、按 `ObjectId` 筛选
- 编辑 `ObjectId`、`LayerId`、`GroupId`、`GridType`、`HP`、`AccessableToolType`、`ObjectRotation`、`Position x/y/z`
- 支持删除单个物件、批量删除同 `ObjectId` 全部物件（均需二次确认）
- 注意：`ObjectId` 对应的具体物件名称尚未逐一确认，删除前请备份存档

### 配方与收藏
- 已学/已做料理配方、风车制作配方列表（逗号分隔，实时识别物品名）
- 展示架 9 格奖杯/纪念品 ID，支持物品选择器
- 品牌物品 / 品牌动物列表（高级折叠区）
- 称号 `SettingTitleId`、全部完成/全部领取（二次确认）、已解锁成就列表

### 节日活动
- 22 个节日/比赛的参加次数、状态、得分、最高分、搭档等
- 列表 + 详情交互，只显示该节日实际拥有的字段
- 全局 `CurrentFestival` / `IsCloseReception`

### 商店与集市
- 集市摊位升级次数、奖励槽、抽奖计数
- `ShopData.LimitedItems` 限量商品已购数（支持全部清零）
- `LotteryStatusList` 抽奖状态

### 系统与高级
- `SlotSystem`：`CameraZoom`、`DispPortRait`、`GamePadVibrate`
- `System`：音量、`EnableVSync`、`EnableSSAO`、`EnableDOF`、`EnableAntiAliasing` 等
- **高级 JSON**：查看/编辑解码后的 JSON 文本，适合排错或修改尚未集成界面的字段

---

## 环境要求

- Python 3.10+
- Flet 1.x（已在 `flet 1.1.4` 测试）
- pypinyin 0.50+（物品拼音搜索）

```bash
python3 -m pip install -r requirements.txt
```

---

## 使用方法

```bash
python3 save_editor.py [存档目录]
```

- 不传参数时，默认读取项目目录下的 `SaveData/save`
- 存档目录应包含 `Data0`~`Data3`、`SlotSystem0`~`SlotSystem3`、`System` 等文件
- 启动后可点击右上角 **选择目录** 切换存档目录

### 操作流程
1. **关闭游戏**（避免游戏覆盖存档）
2. 启动工具并选择存档目录
3. 在对应页签修改数据
4. 列表类页面修改后点击 **应用修改**；切换条目时会自动应用已输入的合法修改
5. 点击右上角 **保存修改**
6. 工具自动备份原文件并写回
7. 重新启动游戏加载存档

> 建议定期额外备份存档；批量修改或删除场景物件前尤其需要备份。

---

## 存档格式说明

### 外层存档文件（`Data0`~`Data3` 等）
```
file = LE32(key)
     + XOR( raw_deflate( HMAC_SHA256(固定密钥, json_utf8) + json_utf8 ), MT19937(key) 低字节流 )
```
`MT19937` 实现对应游戏内 `BokuMono.Utility.RandomMT`。

### 内部对象数据（`FieldSaveDatas` / `ToolSaveDatas`）
```
blob = LE32(seed) + XOR( raw_deflate(json_utf8), MT19937(seed) 低字节流 )
```
`FieldSaveDatas` 中为 `CropObjectSaveDatas`、`RidgeObjectSaveDatas`、`GeneralObjectSaveDatas` 等；`ToolSaveDatas[].SaveData` 为 `{Id, ToolType, Level}`。

---

## 项目结构

```text
.
├── save_editor.py    # 主程序：存档编解码 + Flet 界面 + 各编辑器
├── item_data.py      # 物品 ID -> 中文名称映射
├── requirements.txt  # Python 依赖
├── README.md
└── .gitignore        # 忽略本地存档、快照、金手指等运行时目录
```

---

## 已知限制

- 田地数据目前只编辑 `FieldId=1` 的 Crop/Ridge 对象；其他 `FieldId` 的 Crop/Ridge、`AnimalObjectSaveData` 与 `FieldCreateLayerIdDatas` 尚未提供编辑界面
- `RideableAnimalData` 仅编辑原生的整数/浮点/布尔标量字段，不处理 Guid 与嵌套对象
- `ExpansionData`、`ReinForceData` 等位标志字段缺少官方位含义说明，修改前务必确认并备份
- `GeneralObjectSaveData` 的 `ObjectId` 与具体场景物件尚未建立完整映射，删除可能影响设施，请先备份
- 工具 `Id` / `Level`、配方 ID、称号 ID、品牌 ID 等不做主数据合法性校验，填错可能导致显示异常或存档异常
- 字段含义基于存档 JSON 结构与社区 wiki 推测，游戏版本更新后格式可能变化
- 主要针对 **Switch v1.5.0** 存档格式验证；其他平台/版本请先备份测试

---

## 免责声明

- 本项目仅用于个人学习、离线存档编辑与数据研究
- 请勿用于在线作弊、商业用途或传播修改后的存档
- 修改存档有损坏风险，请自行备份；因使用本工具造成的任何损失由使用者自行承担
- 游戏及相关商标归其各自权利人所有
