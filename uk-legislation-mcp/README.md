# uk-legislation-mcp

**UK legislation and case law** over MCP, read live from official sources under the Open Government Licence v3.0.
No key, no index. Needs `pypdfium2` (fast) or `pypdf` for judgments published as PDF only.

| Tool | Purpose |
|---|---|
| `search_legislation` | Search the text of legislation.gov.uk; results are sections |
| `get_provision` | Official text of one provision, today or on a past date, with the amendments not yet in it |
| `get_contents` | Table of contents, or only the provisions that hold the given words |
| `search_caselaw` | UK Supreme Court, Employment Appeal Tribunal, Upper Tribunal; first instance tribunals on request |
| `get_decision` | Full text by id or neutral citation |
| `server_status` | Version, sources, limits |

## Limits

- Search with the words the statute uses. The site has no legal synonyms and ranks long Acts first; the server asks
  for the exact phrase first, then the title, then word pairs, then all words.
- The published text can lag behind the law. `amendments_not_in_text` lists changes to the provision that are not in
  the text yet or are dated in the future.
- The Supreme Court's site searches case names, citations and issue summaries, not the judgment text.
- The Court of Appeal, the High Court, the House of Lords and the courts of Scotland and Northern Ireland are not
  read. Results say so and link to the official search.
- Text needs the shared rate limiter in `arthur-tr-hukuk-mcp/sinir.py`.

```
python server.py                                  # stdio
python server.py --transport http --port 8076     # http://127.0.0.1:8076/mcp
```

MIT licensed. Part of [arthurlegal-mcp](https://github.com/beerbottle90/arthurlegal-mcp).
