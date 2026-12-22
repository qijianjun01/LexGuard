# 固定合成合同评测

在 `backend` 目录运行。默认只执行本地规则，不连接模型。

~~~powershell
..\.venv\Scripts\python -m eval.run
..\.venv\Scripts\python -m eval.run --split holdout
..\.venv\Scripts\python -m eval.run --split all --export-docx .\eval-docx
~~~

样本见 `cases.py`。每份为独立的简化合成合同，按整份固定划分 20 份开发集和 10 份留出集。场景及文本指纹用于检查重复。标注含领域、从 1 开始的段落位置、严重度和待核适用依据。位置 0 表示全文缺项。全部标注均待人工复核，样本较短且包含重复的常见合同表述。上线前需要人工复核标注、增加真实结构变化和跨条款样本。

评测按领域和段落位置对高风险进行一对一匹配。同一位置同领域的重复命中合并计算。未映射的条款命中计为误报。报告包含 TP、FP、FN、精确率、召回率及其分子分母、误报漏报位置、失败案例、完成样本的耗时 P50 和 P95。失败样本单独计数，不进入准确率分母。P95 使用最近秩。离线耗时仅指规则扫描，不能用作上传到待复核耗时。

## 本机接口

先启动已配置的本机后端，并将访问令牌写入当前进程的 `LEXGUARD_EVAL_TOKEN` 环境变量。接口方式会上传合成文件并在完成或失败后删除本次创建的任务。删除失败的任务 ID 会出现在 `cleanup_failures`。

单独使用 `--api-url` 时连接 `https://127.0.0.1:8443`。默认信任项目根目录的 `.local/cert.pem`，文件不存在时使用系统信任库。Compose 使用其他证书时可通过 `--ca-cert` 指定 PEM 文件。TLS 证书和主机名校验始终启用。

~~~powershell
..\.venv\Scripts\python -m eval.run --api-url --mode rules
..\.venv\Scripts\python -m eval.run --api-url https://127.0.0.1:8444 --mode rules
~~~

在明确允许使用已配置模型后，可分别运行以下三种模式。模型调用可能产生费用，默认不会启用。

~~~powershell
..\.venv\Scripts\python -m eval.run --api-url --mode full --allow-model
..\.venv\Scripts\python -m eval.run --api-url --mode single --allow-model
..\.venv\Scripts\python -m eval.run --api-url --mode dual --allow-model
~~~

默认使用开发集。对比时固定模型版本、配置、样本和脱敏策略，分别保存各模式的标准输出。引用通过率要求服务端核验通过且本地法源字段与适用领域校验通过。证据不足率按未通过核验的发现占比计算。接口返回的错误与超时单独列出。未取得的数据输出 `null`。配置 `LEXGUARD_INPUT_PRICE` 和 `LEXGUARD_OUTPUT_PRICE` 为每百万 token 的价格后，才估算成本，两者应使用同一货币单位。

曾用于调试或修正的样本只作回归。复标争议由人工记录并复核，修改后应以新留出集独立验证。

## 独立评测集

`--split independent` 为首次 15 份独立样本，已用于后续诊断，现只作回归。`--split validation` 是修正后单独生成并固定的第二批 22 份，首次结果见 [独立评测](../../docs/risk-validation.html)。原有 `dev`、`holdout` 和 `all` 的范围保持不变。两批预标注仍需人工复核。完整性测试核对文件摘要、合同指纹、段落位置与跨批去重。命令行逐份运行，报告的六并发用时不能直接与串行比较。

~~~powershell
..\.venv\Scripts\python -m eval.run --split independent --mode rules
..\.venv\Scripts\python -m eval.run --split validation --api-url --mode dual --allow-model
~~~

模型模式需要显式提供本机 HTTPS 地址和 `--allow-model`，并配置接口访问令牌。默认的 `all` 不包含独立集。
