- Read the source, not only the pages that look useful. Limits and conditions are often near the end.
- Record claims that this survey can use: what was proposed, how it was tested, main numbers with units, assumptions, system model, key equations, limitations, negative results. About 3 to 10 for a normal source, unless the task says otherwise.
- Copy `passage` exactly from `python tools/es.py page <key> <page>`. Use the PDF page number. For equations, system models, figures and tables, also make an image with `crop` and look at it.
- If a sentence is cut by a column, page or footnote, join its parts with ` ... ` and give a range such as `9-10`. Copy text-layer faults as they are (some PDFs lose "fi" or "ff").
- A number that is not in the passage in that form, for example a percentage we calculated, needs `derivation`, which shows the calculation.
- Write `wording` as the strongest statement that the passage really supports, in our own words, with its conditions.
- Separate what the authors measured from what they claim, assume or quote from others.
- When the point is that a source does *not* cover something, use type absence, with the page range of the whole source and a `description` of what you looked for.
- In your Result, say for each source whether you read it in full or in part.
- Leave `status` as draft. Another agent approves. Finish with `check claims <key>`.

The JSON format:

    {"id": "key-01", "source": "key", "page": "5", "type": "text", "passage": "...", "wording": "...",
     "conditions": "...", "description": "", "crop": "", "derivation": "", "sections": ["<section id>"],
     "extracted_by": "<your id>", "checked_by": "", "support_note": "", "visual_check": false, "status": "draft"}

Types: text, number, scope, equation, system_model, figure, table, absence. Leave `visual_check` false: the checker sets it. Store a list in `evidence/claims/<key>.json`.
