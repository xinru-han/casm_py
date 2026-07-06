# 开发与部署指南

## 代码修改与自动推送

### 快速推送

修改代码后，使用 `auto_push.sh` 脚本自动提交并推送到 GitHub:

```bash
# 使用自动时间戳提交信息
./auto_push.sh

# 自定义提交信息
./auto_push.sh "修复 beef 中的 XX 问题"
```

脚本会:
1. 检查是否有未提交的更改
2. 自动 `git add -A`
3. 创建提交信息(带时间戳或自定义)
4. 推送到 `origin main`

### 手动提交

如果需要更细致的控制:

```bash
# 查看更改
git status
git diff base/casm/model.py    # 查看特定文件

# 分步提交
git add base/                   # 只添加 base 文件夹
git commit -m "优化求解器精度"
git push origin main

# 多个逻辑更改，分别提交
git add beef/beef_policy.py
git commit -m "增加配额政策处理"
git add base/casm/model.py
git commit -m "扩展 model.py 以支持外生定价"
git push origin main
```

## 代码组织

### base/ — 基准模型

核心模块，对应 GAMS 各部分:
- `casm/gdxxrw.py` — Excel 数据读取
- `casm/data.py` — 数据初始化 (0DATA.GMS)
- `casm/calib.py` — 校准与系数 (1CALIBRATION.GMS)
- `casm/model.py` — MCP 求解器 (2MODEL.GMS)
- `casm/simulate.py` — 动态循环 (BASE.GMS)
- `casm/output.py` — 结果表 (4OUTPUT.GMS)

**修改指南:**
- 输入数据逻辑 → `casm/data.py`
- 校准公式 → `casm/calib.py`
- 求解器、闭合、变量 → `casm/model.py`
- 外生增长率、动态循环 → `casm/simulate.py`
- 结果表定义、宏观计算 → `casm/output.py`
- Excel 读取细节 → `casm/gdxxrw.py`

### beef/ — 牛肉模拟

建立在 base 之上的政策应用:
- `beef_policy.py` — 配额、关税、汇率政策机制
- `beef_run.py` — 170 个情景循环与输出

**修改指南:**
- 新增或调整政策参数 → `beef_policy.py` 顶部常数
- 新增情景矩阵 → `beef_run.py` 的 scenario tables
- 新增政策闭合 → `beef_policy.py` 中 `solve_*` 方法
- 模型重解细节 → 继承的 `casm/model.py`

## 测试与验证

### BASE 情景

```bash
cd base
python3 run_base.py        # 求解 BASE 2026-2035
python3 compare.py         # 与 GAMS 3RESULTCOM.XLSX 比对
```

验证成功标志:
- 11 次求解全部收敛(|F| < 1e-10)
- 所有 8798 单元格偏差 ≤ 1.7e-07

### 牛肉模拟

```bash
cd beef
python3 beef_run.py        # 求解 170 情景
```

验证成功标志:
- 生成 `beef_comparison.csv`
- 所有结果偏差 ≤ 0.06%(对标 2026-06-23 参考运行)

## 常见修改模式

### 1. 添加新商品

**假设:** 要添加一种新商品(如大豆油)

步骤:
1. 编辑数据源 `CASM20260514/0DATA.XLSX` 的 INDEX 表和参数表
2. 更新 `base/casm/data.py` 中的商品集合定义(如需要)
3. 重新运行 `python3 base/run_base.py`，验证数据加载
4. 提交: `./auto_push.sh "添加大豆油商品"`

### 2. 调整供给/需求弹性

**假设:** 要改牛肉的供给弹性从 0.23 改为 0.25

步骤:
1. 修改 `CASM20260514/1PARAMETER.XLSX` 中的参数
2. 验证 `base/casm/calib.py` 的读取逻辑
3. 运行 `python3 base/run_base.py` 验证变化合理
4. 如需在 beef 中同步修改，更新 `beef/beef_policy.py` 的常数
5. 提交: `./auto_push.sh "调整牛肉供给弹性 0.23→0.25"`

### 3. 添加新政策情景

**假设:** 要在 beef 中加入"进出口禁令"情景

步骤:
1. 在 `beef/beef_policy.py` 中添加新闭合方法(如 `solve_embargo()`)
2. 在 `beef/beef_run.py` 中添加情景矩阵(如 `EMBARGO = {...}`)
3. 在 `main()` 循环中调用新情景
4. 运行 `python3 beef/beef_run.py` 验证
5. 提交: `./auto_push.sh "添加进出口禁令政策情景"`

### 4. 修复求解不收敛

**症状:** 某个情景求解时 |F| > 1e-7

调试步骤:
1. 查看 `beef_run.py` 输出中的 `resid` 值
2. 检查该情景的初值(px0/qm0/qe0)是否接近解
3. 在 `model.py` 中调整：
   - `tol` 参数(求解精度)
   - `maxit` 参数(最大迭代)
   - 数值 Jacobian 步长 `h`
4. 重新测试验证
5. 提交: `./auto_push.sh "改进求解器收敛性(关税情景)"`

## CI/CD(可选)

未来可在 GitHub Actions 中自动:
- 推送时运行 `base/compare.py`
- 推送时运行 `beef/beef_run.py` 并记录时间戳
- 生成每次运行的验证报告

示例 `.github/workflows/verify.yml`:

```yaml
name: Verify CASM
on: [push]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - uses: actions/setup-python@v4
        with:
          python-version: "3.10"
      - run: pip install numpy pandas openpyxl
      - run: cd base && python3 run_base.py
      - run: cd beef && python3 beef_run.py
```

## 版本控制约定

- **提交信息格式:** 英文/中文皆可，简洁说明修改内容
- **提交频率:** 每个逻辑完整的修改(新特性、bug fix、参数调整)就提交一次
- **分支:** 暂用 `main`,若日后有多个并行开发可创建 `develop` 分支

## 联系与问题

遇到问题或需要新特性:
1. 在本地 branch 中开发测试
2. 提交到 GitHub
3. 联系 hanxinru888@gmail.com

---

**最后更新:** 2026-07-06  
**当前版本:** 1.0 (BASE 校验 + 牛肉政策 v1)
