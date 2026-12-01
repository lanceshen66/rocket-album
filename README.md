# 火箭图鉴 · Rocket Album

全球运载火箭图鉴：**247 个型号**，现役与退役，飞过的和没上过天的。一张卡片一个型号，参数、发射记录、图片，每天自动更新。

灵感来自 [huashu-bird-sticker](https://github.com/alchaincyf/huashu-bird-sticker)（每种鸟一张白边贴纸）和 [rocketdb.net](https://rocketdb.net/)（每枚火箭一张参数页）。

```
site/index.html        # 网格图鉴：搜索、国家 / 年代 / 状态筛选、排序
site/rocket/*.html     # 247 个详情页：参数表、发射记录、高度对比、同族型号
site/stats.html        # 统计：国家分布、首飞年代、发射次数榜、运力榜
site/about.html        # 数据来源、收录规则、授权
```

## 快速开始

```bash
pip install -r requirements.txt

python tools/fetch_ll2.py      # 1. 拉 LL2 全量快照（6 个请求）
python tools/build_dataset.py  # 2. 快照 + 人工层 -> data/rockets.json
python tools/fetch_images.py   # 3. 下载并统一图片尺寸（可断点续跑）
python tools/cutout.py         # 4. 抠图做白边贴纸（可跳过，站点自动降级为照片卡）
python tools/build_site.py     # 5. 生成 site/
```

打开 `site/index.html` 即可，不需要起服务器：所有数据都烤进 HTML，没有 `fetch`。

## 为什么数据层要这样切

这个项目唯一的架构原则是**自动与人工分开**，因为“持续更新”的项目通常死在第二轮同步上——手改的中文名被脚本覆盖，改两次就没人再改了。

| 目录 | 谁写 | 下次同步会怎样 |
| --- | --- | --- |
| `data/raw/launchers.ll2.json` | `fetch_ll2.py` | 整份覆盖，只增不减的来源快照 |
| `data/rockets.json` | `build_dataset.py` | 重新生成，可以随时删掉重建 |
| `data/manual/overrides.yaml` | **人** | **只读，永不写入** |
| `data/images.json` | `fetch_images.py` | 追加，已有条目保留 |

## 收录规则

LL2 里有 532 个“火箭配置”，直接铺出来会变成参数表：Delta 一家 54 条，其中一半是 `Delta 0300`、`Delta 0900` 这种连资深航天迷都不看的编号变体。所以：

1. **进图鉴的门槛**——有图，或飞过 3 次以上，或在航天史上有名字（土星五号、N1、能源号、航天飞机……）。
2. **同族只留代表**——每个家族保留最有代表性的 2–9 个型号（家族越有名留得越多），其余全部进详情页的「同族其他型号」表，信息不丢。
3. **同名记录合并**——LL2 会把同一个名字挂 25 条（`Delta II` 的不同子配置），按飞行记录深浅留一条，否则图鉴里会连续出现 25 张一样的卡。
4. **伞形记录剔除**——LL2 会在真实配置旁边额外放一条同名 0 发射的总记录（`Starship`、`Ariane 6`），自动识别去掉，否则会出现两个星舰。

结果：532 个配置 → 399 个有资格 → **247 张卡片**，125 个家族，20 个国家 / 地区。

## 图片

1. 优先用 LL2 记录里的图（1920px 级的原图）；
2. 缺图时按型号名去 Wikimedia Commons 检索，并把**作者、许可、原图页面**写进 `data/images.json`，详情页底部逐张标出；
3. 抠图用 `rembg` 的 u2net 模型，带质量闸门：遮罩覆盖率 2%–62%、最大连通域占比 ≥75%，不达标就**不抠**，站点自动退回照片卡——宁可照片难看，也不要一张抠坏的贴纸；抠出来不是竖构图（高 ≥ 宽 × 1.8）同样退回照片；个别型号在 `overrides.yaml` 的 `photo_only` 里点名，永不走贴纸版式。

## 每日更新

`.github/workflows/update.yml`：每天 UTC 20:00（北京时间次日 04:00）跑一遍完整流水线，提交 `data/` 与 `assets/` 的增量，然后发布 `site/` 到 GitHub Pages。

LL2 免费额度是 15 请求/小时，一次全量刷新 6 个请求，所以不花钱也够跑每天一次。有 Patreon token 的话设 `LL2_TOKEN` 环境变量即可提速。

## 字段说明

`data/rockets.json` 每条卡片的主要字段：

| 字段 | 含义 |
| --- | --- |
| `slug` / `id` | 稳定标识，详情页文件名就是它 |
| `name` / `name_zh` | 英文原名 / 中文名（`overrides.yaml` 可覆盖） |
| `family` / `family_zh` | 家族，用于归并与详情页分组 |
| `status` | `active` 现役 / `retired` 已退役 / `development` 在研 / `cancelled` 已取消 |
| `maiden` | 首飞日期，`null` 表示尚未首飞 |
| `length_m` `diameter_m` `mass_t` | 高度 / 直径 / 起飞质量 |
| `leo_kg` `gto_kg` `thrust_kn` | 运力与起飞推力 |
| `launches` `success` `failure` `success_rate` | 发射记录 |
| `cost_usd` | 单发成本（LL2 有则填） |
| `variants[]` | 同族其余型号，含发射次数与状态 |

## 人工层怎么写

`data/manual/overrides.yaml`：

```yaml
exclude:            # 不想收录的型号
  - Apollo LM
zh:                 # 中文名覆盖
  Falcon 9: 猎鹰9号
image:              # 换成 Commons 上更清楚的那张
  Falcon 9: https://upload.wikimedia.org/...
  Long March 2F/G:  # 也可以写成对象，多带授权信息，详情页会照此标注
    url: https://commons.wikimedia.org/wiki/Special:FilePath/xxx.jpg?width=1400
    page: https://commons.wikimedia.org/wiki/File:xxx.jpg
    license: CC BY-SA 4.0
    credit: 摄影者 / 机构
photo_only:         # 只放照片、不用抠图（抠出来会连发射塔一起带走）
  - Saturn V
family:             # LL2 里 family 为空的，补上便于归并
  Electron: Electron
```

## 授权

- 代码：MIT
- 本项目整理后的数据：CC BY 4.0（署名指向本仓库）
- 原始数据：Launch Library 2 / The Space Devs，按其条款使用
- 图片：版权归各摄影师与机构，按原许可使用并逐图标注；如你是权利人且不希望被使用，开 issue 即刻替换

本图鉴是资料汇编，不构成发射服务或工程选型建议；参数以厂商与官方文件为准。
