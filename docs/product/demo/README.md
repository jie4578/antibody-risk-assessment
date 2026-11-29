# 公开合成教学材料

**AB-RD-DEMO-001 · SYNTHETIC / DEMO**。[操作演练](../DEMO_WALKTHROUGH.md)

| 材料 | 来源与用途 |
| --- | --- |
| sequence.fasta | 既有演示的人工构造 120 aa，无真实抗体身份；取序列部分输入 VH |
| batch_candidates.csv | 该合成序列及教学片段组成的两行格式示例，不是真实候选筛选结果 |
| biolab/ | 真实独立 BioLab 0.1.0 CLI 对合成标准点生成的报告；选 report_manifest.json，保留原摘要 |
| literature/ | 文献助手 v0.4 预览处理合成教学文档生成的 v2 结果；选 batch_manifest.json，不是真实论文 |
| SOURCE_HASHES.json | 原样复制文件的摘要，用于字节一致性检查，不是生产者认证 |

BioLab 参考提交 dcc7ac4a9accae4a03ad7857950169e0f2ed640c；文献助手参考提交 99ac4a54de687239b68b57ace19b24ecb32c6269。材料由既有合成验收产物逐文件复制，没有编辑报告/摘要制造匹配。BioLab 源码项目 MIT；这里不附第三方引擎、二进制或源码归档，保留输出原来源和限制。

本目录没有公司序列、私人 PDF、密钥、模型或数据库。不附原教学 PDF，不能声称独立核验了原 PDF 或科学事实。不存在伪造真实论文、DOI 或共同样品身份。

局部 `.gitattributes` 保留上游原始 CRLF/LF 字节，防止 Git 换行转换破坏 manifest 摘要；不要让编辑器自动重写这些结果文件的换行。格式检查允许原有 CR 作为行尾，仍检查末尾空格、多余空行和缩进空白。规则只作用于本演示目录，不修改生产读取机制或原报告。

ELISA L≈0.1 AU、U≈2.1 AU、C≈10 ng/mL、B≈1；C 是中点，不是样品浓度。保留 curve_validated=false 和 validated_quantification_enabled=false。文献 3 原始记录、2 引文组不代表独立实验数量。三个来源仅同属教学案例，无共同分子或样品身份。
