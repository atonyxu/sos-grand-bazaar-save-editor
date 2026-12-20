# STORY OF SEASONS: Grand Bazaar 存档修改器

> **sos-grand-bazaar-save-editor** — 面向《牧场物语 来吧！风之繁华集市》（STORY OF SEASONS: Grand Bazaar，2025 重制版）的存档解析与可视化修改工具。

使用 Python + Flet 构建，可直接读取游戏存档文件、修改后重新编码写回。包含玩家数据、物品背包、NPC 好感、动物、农田与作物、配方收集、节日活动、商店与集市、系统设置等编辑页面。

> 本项目为个人学习性质的第三方工具，与 Marvelous / XSEED / Nintendo 无任何关联。

---

## 功能特性

### 存档与基础信息
- 支持 `Data0` / `Data1` / `Data2` / `Data3` 多存档读取与切换
- 支持 `SlotSystem0`~`SlotSystem3` 与 `System` 配置文件
- 玩家名、牧场名、集市店名、金钱、快乐点数、游玩时间、体力/上限、生日、性别、世界种子、单日记录等
- `BazaarSaveData`：发展等级、销售额、评价销售额、声望、最高售价等
- `ToolData`：水壶当前水量（上限随水壶等级 80~200）
- 自动备份：写盘前备份到 `~/SOS_GrandBazaar_SaveBackups/<时间戳>/`
- 写盘采用临时文件 + 原子替换，并在编码后自动解码自检

### 物品栏
共 5 个物品列表编辑器：
- 背包 `BagItemSaveData`
- 仓库 `HouseStorageSaveData`
- 工具栏 `BagToolSaveData`
- 集市装饰仓库 `BazaarCustomPartsStorageSaveData`
- 集市摊位仓库 `DeckStorageSaveData`

支持按名称/ID 搜索选择物品，编辑数量、品质、新鲜度、包装，清空槽位，显示空槽位，放入第一个空槽等。物品名称映射来自 `item_data.py`。

### 角色与动物
- **NPC 好感**：列表 + 搜索/筛选，详情面板编辑好感点数、礼物数量、对话次数、`CapDayTick` 等；编辑婚约/结婚对象
- **动物**：农场动物与宠物统一列表，编辑亲密度、心情、健康度、成长天数、怀孕状态、训练点数等

### 农田与环境
- 地下室四季太阳石（春/夏/秋/冬）
- `ExpansionData` 扩建/解锁标志位（折叠高级区）
- `ReinForceData` 田地强化与养蜂场花坛状态
- `MushroomData` 蘑菇原木：菌种、生长阶段、阶段天数、产出品质、可疑蘑菇等
- `FlowerPotData` 花盆物品与名称预览
- `FieldSaveDatas` 概况查看

### 田地与作物（已解码二进制对象数据）
已逆向解析 `FieldSaveDatas` 中的对象字节数组：
```
blob = LE32(seed) + XOR(raw_deflate(json_utf8), MT19937(seed) 低字节流)
```
目前可编辑 `FieldId=1` 主农田的 9×6 = 54 格：
- **田地状态 `RidgeObjectSaveData`**：是否浇水、是否施肥、肥料加成、注销日、上次浇水时间戳（只读）
- **作物对象 `CropObjectSaveData`**：`CropId`、`GrowthLevel`、`HP`、`Waters`、`WateringCount`、`SeedCropId`、`SeedQuality`、`RepeatCount`、`RotType`、`RandomValue`、`IrregularProb`、`FertilizerBonus`、`QualityValueBonus`、`QuantityBonus`、`SavedQualityValueBonus`
- 列表显示位置、作物名/ID、阶段、浇水/施肥状态、水分
- 筛选：只看未浇水 / 只看未施肥
- 快捷操作：全部浇水、全部施肥
- 物品选择器选择作物 ID，一键同步 `SeedCropId`
- 切换格子自动应用修改；非法输入会阻止操作并提示

> 未修改的 Crop/Ridge 数据块保持原始字节不变，仅重新编码被修改的数据块。

### 配方与收藏
- 已学/已做料理配方列表，逗号分隔并实时显示识别出的物品名
- 风车制作配方列表
- 展示架 9 格奖杯/纪念品物品 ID，支持物品选择器
- 品牌物品 / 品牌动物列表（折叠高级区）
- 称号设置 `SettingTitleId`、全部完成/全部领取（二次确认）
- 已解锁成就列表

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
- **高级 JSON**：直接查看/编辑解码后的 JSON 文本，适合排错或修改其他字段

---

## 环境要求

- Python 3.10+
- Flet 1.x（已在 `flet 1.1.4` 测试）

安装依赖：

```bash
python3 -m pip install -r requirements.txt
```

> 如果使用虚拟环境：
> ```bash
> python3 -m venv .venv
> source .venv/bin/activate
> pip install -r requirements.txt
> ```

---

## 使用方法

```bash
python3 save_editor.py [存档目录]
```

- 不传参数时，默认读取项目目录下的 `SaveData/save`
- 存档目录应包含 `Data0`~`Data3`、`SlotSystem0`~`SlotSystem3`、`System` 等文件
- 也可以启动后点击右上角 **选择目录** 切换存档目录

### 操作流程
1. **关闭游戏**（至少不要让它继续覆盖存档）
2. 启动工具并选择存档目录
3. 在对应页签修改数据
4. 列表类页面修改后点击 **应用修改**；切换到其他条目时会自动应用已输入的合法修改
5. 点击右上角 **保存修改**
6. 工具会自动备份原文件并写回
7. 重新启动游戏加载存档

> 建议定期使用外部方式额外备份存档，避免误操作或修改了游戏无法接受的值。

---

## 存档格式说明

### 外层存档文件（`Data0`~`Data3` 等）
```
file = LE32(key)
     + XOR( raw_deflate( HMAC_SHA256(固定密钥, json_utf8) + json_utf8 ), MT19937(key) 低字节流 )
```
`MT19937` 实现对应游戏内 `BokuMono.Utility.RandomMT`。

### FieldSaveDatas 对象数据
```
blob = LE32(seed) + XOR( raw_deflate(json_utf8), MT19937(seed) 低字节流 )
```
其中 JSON 为 `{"CropObjectSaveDatas":[...]}`、`{"RidgeObjectSaveDatas":[...]}` 等对象列表。

---

## 项目结构

```text
.
├── save_editor.py    # 主程序：存档编解码 + Flet 界面 + 各编辑器
├── item_data.py      # 物品 ID -> 中文名称映射
└── README.md
```

`.gitignore` 默认忽略本地存档、快照、金手指等运行时目录，避免把个人存档提交到仓库。

---

## 已知限制

- 目前只对 `FieldId=1` 的 Crop/Ridge 对象加入编辑；其他 `FieldId`、`GeneralObjectSaveData`、`AnimalObjectSaveData` 与 `FieldCreateLayerIdDatas` 仅展示或未解析编辑
- `ExpansionData`、`ReinForceData` 等位标志字段缺少官方位含义说明，修改前务必确认并备份
- 配方 ID、称号 ID、品牌 ID 等不做主数据合法性校验，填错可能导致显示异常或存档异常
- 字段含义基于存档 JSON 结构与社区 wiki 推测，游戏版本更新后格式可能变化
- 主要针对 **Switch v1.5.0** 存档格式验证；其他平台/版本请先备份测试

---

## 免责声明

- 本项目仅用于个人学习、离线存档编辑与数据研究
- 请勿用于在线作弊、商业用途或传播修改后的存档
- 修改存档有损坏风险，请自行备份；因使用本工具造成的任何损失由使用者自行承担
- 游戏及相关商标归其各自权利人所有
