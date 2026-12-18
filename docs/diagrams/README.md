# Mermaid diagram assets

- Source files: `sources/<document path without .md>/<number>.mmd` (editable, authoritative).
- Generated files: `images/<same path>/<number>.png` (do not edit manually).
- Existing Markdown embeds relative PNG paths and links the Mermaid source separately.
- Renderer: pinned Mermaid CLI 11.12.0, Node.js 22, Noto CJK Korean fonts, white background, 2× rendering scale. No AI or external rendering API is used.
- GitHub Actions: [render-mermaid.yml](../../.github/workflows/render-mermaid.yml). On relevant dev pushes or manual dispatch, the workflow validates source/image links, renders all PNGs and commits only generated images. It never force-pushes. A newer dev commit supersedes an older render. The first render must finish before all image links work.

## Update diagrams

Edit the existing .mmd file, not the PNG. For a new diagram create an .mmd file under sources/, and add the corresponding relative PNG embed and source link to the original Markdown. Do not add inline Mermaid fences. Remove both references and the source when deleting a diagram; stale PNGs are removed on the next successful render.

Local Linux render (install Node.js 22, Python 3.12, Git and fonts-noto-cjk first):

```sh
npm install --global @mermaid-js/mermaid-cli@11.12.0
python scripts/render-mermaid.py --check-links
python scripts/render-mermaid.py --jobs 2
```

If any rendering fails, the script reports affected source paths and does not apply partial PNG updates. See [Mermaid CLI](https://github.com/mermaid-js/mermaid-cli).

## 문서별 원본 (60개)

| 문서 | 도식 수 |
|---|---:|
| [OPTIONAL-SERVICES-PLAN.ko.md](../OPTIONAL-SERVICES-PLAN.ko.md) | 1 |
| [Watari_Class_Diagram_v0.0.1.md](../Watari_Class_Diagram_v0.0.1.md) | 2 |
| [Watari_ERD_v0.0.1.md](../Watari_ERD_v0.0.1.md) | 5 |
| [Watari_Functional_Specification_v0.0.1.md](../Watari_Functional_Specification_v0.0.1.md) | 1 |
| [Watari_SDS_v0.0.1.md](../Watari_SDS_v0.0.1.md) | 2 |
| [Watari_SRS_v0.0.1.md](../Watari_SRS_v0.0.1.md) | 1 |
| [Watari_Sequence_Diagram_v0.0.1.md](../Watari_Sequence_Diagram_v0.0.1.md) | 17 |
| [Watari_UI_Specification_v0.0.1.md](../Watari_UI_Specification_v0.0.1.md) | 1 |
| [light/DIAGRAMS.md](../light/DIAGRAMS.md) | 12 |
| [light/README.md](../light/README.md) | 1 |
| [matsuda/DIAGRAMS.md](../matsuda/DIAGRAMS.md) | 4 |
| [mikami/DIAGRAMS.md](../mikami/DIAGRAMS.md) | 4 |
| [ryuzaki/DIAGRAMS.md](../ryuzaki/DIAGRAMS.md) | 8 |
| [ryuzaki/README.md](../ryuzaki/README.md) | 1 |
