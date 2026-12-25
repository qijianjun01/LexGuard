# 契盾 LexGuard

契盾用本地规则和可选的 AI 模型审查中文 DOCX 合同。逐条复核风险和修改依据后，可导出列有原文、确认文本和未决事项的 Word 对照稿。

| 合同类型 | 审查立场 | 重点条款 |
| --- | --- | --- |
| 软件开发 | 开发方（乙方） | 验收、回款、违约责任、知识产权 |
| 住宅租赁 | 承租人或出租人 | 租金、押金、交付维修、违约与退租 |

## 审查示例

> **原文**　验收以甲方满意为准。

**风险**　缺少可验证的验收标准，开发方难以确定验收和回款时间。

**建议**　双方按约定的功能清单和测试标准验收，甲方书面列出未通过的事项。

[查看示例合同](docs/samples/standard.docx) · [查看修订对照稿](docs/samples/standard-review.docx)

## 本地启动

Windows 需要 Docker Desktop 和 Python 3.12（或 uv）。启动 Docker 后，在仓库根目录打开 PowerShell。

```powershell
.\start.ps1 -Compose
```

本地规则审查无需模型密钥。服务就绪后，可打开 [API 文档](https://127.0.0.1:8443/docs)。

[开发与配置指南](docs/guide.md) · [评测方法](backend/eval/README.md)

审查结果供人工复核，不构成法律意见。
