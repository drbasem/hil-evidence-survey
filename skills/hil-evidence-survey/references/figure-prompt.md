# Prompt for an external image model

Save it as `prompts/<figure id>.md`. Fill in every line; delete none.

```text
Create a clean technical diagram for a scientific journal.
Purpose: <the one idea the reader must understand>
Layout: <size ratio, for example 2:1; reading direction>
Elements, with exact labels: <list each box, arrow and label, spelled exactly>
Relations: <A sends X to B; B contains C ...>
Style: flat vector, white background, sans-serif labels readable at <column width> cm,
at most 4 colors that stay distinct in grayscale, no 3D, no shadows, no decoration.
Do not add: any label, number, logo, person or element that is not listed.
Output: SVG or PDF if possible, otherwise PNG at 300 dpi or more.
```

When the image comes back, compare every label and arrow with the list, since image models often misspell or add things. Record the image model in `figures.json`, and check that the venue allows AI-generated figures.

`figures.json` entry:

```json
{"id": "taxonomy", "kind": "diagram", "made_by": "external", "file": "figures/taxonomy.pdf",
 "script": "", "prompt": "prompts/taxonomy.md", "tool": "", "author_approved": false}
```
