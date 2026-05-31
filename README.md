# 诺恒水晶进销存管理系统

水晶进口批发业务的全流程管理工具，支持货柜管理、合伙人分账、销售开单、统计分析。

## 适用场景

水晶从国外进口 → 货柜到港 → 货物入库 → 销售出库，整个流程的管理。支持多合伙人共享货柜、跨柜组合销售。

## 核心功能

### 📦 货柜管理
- 新增/编辑货柜（货柜号、卸柜日期、状态）
- 货柜状态流转：在途 → 已入库 → 已售罄
- 每个货柜可关联多位合伙人
- **货物清单**：每个货柜下的货物管理（品名、规格、进货价、重量）
- **杂费管理**：提货费、报关费、运输费等，支持预设类别+发票拍照上传
- 按货柜维度的成本/销售/利润汇总

### 👥 合伙人管理
- 合伙人增删改查
- 货柜与合伙人的关联（不含分账比例，仅标记参与人）
- 按合伙人统计参与的货柜和销售业绩

### 🛒 销售管理
- **跨柜开单**：一笔销售单可从多个货柜选择货物
- **重量计价**：按重量(kg)×单价计算金额，件数为参考信息
- **价格优惠**：支持手动修改确认总价（抹零/优惠）
- **确认流程**：草稿 → 已确认（确认后扣减库存，纳入统计）
- **取消确认**：已确认的订单可撤回，自动恢复库存
- **销售确认单**：生成干净的确认单页面，截图发给客户确认
- **记录销售人/收款人信息**（默认销售人=公司，收款人=客户未付款）

### 📊 产品总览
- 全库所有产品一览，按货柜分组展示
- 实时库存、已售、剩余情况
- 库存进度条可视化
- 库存总成本汇总

### 📈 统计分析
- **按货柜统计**：每个货柜的总成本、销售额、利润、利润率、销售进度
- **销售统计**：多维度筛选（日期范围、货柜、合伙人、货物名称）
- **合伙人统计**：各合伙人参与的货柜及销售利润

### 🔐 系统功能
- 简单密码登录（防止公网随意访问）
- 响应式设计，电脑和手机均可使用
- 通过 Apache/Nginx 反向代理部署

## 技术栈

| 层 | 技术 |
|------|------|
| 后端 | Python 3 + Flask |
| 数据库 | SQLite（文件数据库，一键备份迁移） |
| 前端 | Bootstrap 5 + 自定义 CSS |
| 截图 | html2canvas（确认单截图下载） |
| 部署 | systemd + Apache/Nginx 反向代理 |

## 快速开始

```bash
cd norheng_crystal_web

# 安装依赖
pip3 install Flask flask-cors

# 初始化数据库（自动）
python3 app.py

# 访问 http://localhost:5000
# 默认密码：nh2024
```

## 部署到服务器

```bash
# 上传项目文件到服务器
# 安装 Python + Flask
pip3 install Flask flask-cors

# 启动
python3 app.py

# 或使用 systemd 服务（推荐）
# 见 norheng-crystal.service 配置
```

## 数据备份

所有数据存储在 `crystal.db` 文件，附件图片在 `static/uploads/`。
备份只需复制这两个路径：

```bash
cp /opt/norheng_crystal/crystal.db /backup/
cp -r /opt/norheng_crystal/static/uploads /backup/
```

## 目录结构

```
norheng_crystal_web/
├── app.py                 # Flask 主程序（所有路由）
├── database.py            # 数据库模型 + 初始化 + 迁移
├── config.py              # 配置文件（密码、密钥）
├── requirements.txt       # Python 依赖
├── start.sh               # 启动脚本
├── static/
│   ├── css/style.css      # 自定义样式
│   └── uploads/           # 发票图片上传目录
└── templates/
    ├── base.html          # 基础布局（侧栏+顶栏）
    ├── login.html         # 登录页
    ├── index.html         # 仪表盘
    ├── partners/          # 合伙人管理
    ├── containers/        # 货柜管理
    ├── sales/             # 销售管理
    ├── statistics/        # 统计分析
    └── inventory.html     # 产品总览
```

## 数据库表结构

| 表 | 说明 |
|-----|------|
| partners | 合伙人 |
| containers | 货柜 |
| container_partners | 货柜-合伙人关联 |
| goods | 货物清单 |
| expense_categories | 杂费类别（预设） |
| expenses | 杂费明细 |
| sales_orders | 销售订单 |
| sales_order_items | 销售订单明细 |
