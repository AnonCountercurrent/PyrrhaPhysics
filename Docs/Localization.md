# Physics Manager languages

Use the selector at the top of **Pyrrha > Physics Manager**. The list uses
each language's own name. Maya stores the selection in
`pyrrhaPhysicsManagerLanguage`. For an isolated session, pass the code to
`Tools/Open-Maya2022.ps1` or `Tools/Open-Maya2025.ps1`, for example
`-Language zh-TW` or `-Language es`.

The [README language index](Readme/README.md) lists every panel code,
the name shown in the selector and the corresponding user guide.

The twenty additional languages follow the total-speaker column of the
[2025 ranking](https://zh.wikipedia.org/wiki/%E6%8C%89%E4%BA%BA%E5%8F%A3%E6%8E%92%E5%88%97%E7%9A%84%E8%AF%AD%E8%A8%80%E5%88%97%E8%A1%A8), excluding English, Mandarin and Japanese.
The panel offers Traditional Chinese separately from Simplified Chinese.

A saved selection takes priority over Maya's UI locale. On first use, Chinese
locales with Hant, TW, HK or MO select Traditional Chinese. Hans selects
Simplified Chinese. Egyptian Arabic, Western Punjabi and Tagalog also match
`ar_EG`, `pa_PK` and `fil_PH`, respectively. Unsupported locales use English.
The Manager switches direction for Arabic, Egyptian Arabic, Urdu and Western
Punjabi without changing Maya's application-wide layout.

## What follows the language selector

Single-frame fitting, clip fitting, clip maps, preview materials and wrinkle
layers update in place. You can change languages while inspecting a result.
The selected clip, typed pose names, coefficients and pending confirmations
stay with that result. Changing an input or switching projects still
invalidates the affected checks. Some other tools set their captions when
opened. Reopen those windows to see the new language.

In the failed job report, the cross-section and the layer check, labels and
advice use the panel language. Names, triangle and vertex numbers, job IDs
and the original log are preserved. Numbering starts at zero in capture
order. Each garment in a pair has its own face numbers. A line that misses
the cloth and a line with an uncertain crossing count have distinct results.

## Maintaining the translations

The [language registry](../Source/Python/pyrrha_physics/messages.py) lists the
available choices. The [catalogs](../Source/Python/pyrrha_physics/locales)
are UTF-8 Python dictionaries. Each key is the original Simplified Chinese
string. The English catalog defines the set of translatable controls and
serves as a fallback for a missing entry. Maya loads other catalogs on demand.
Until a language is selected or loaded by the Manager or Wrinkle Layers,
batch scripts retain the original Simplified Chinese diagnostics. Changing languages
does not convert values or change the units used by the solver.

- For fixed controls, set the original caption before `PanelText` captures the
  widgets. Translate whole sentences with placeholders so the insertion point
  can vary by language. Call `tr()` on the template before formatting it.
  Leave fixed form labels in Simplified Chinese until the first panel
  translation. Translating them in a constructor can leave them stuck in
  the language used at startup.
- For a modeless output window, derive from `LocalizedDialog` and call
  `bind_language()` once, after building controls and before adding user
  data. Implement `translate_controls()` for dynamic captions, reports
  and tab labels. Keep data, model objects and selections in place.
  Calling an edit handler here can discard a review or trigger a new job.
- Use `StatusText(template, *values)` for an output task message that should
  follow the current language. It is a string in the language used when the
  event occurred. `current_text(message)` renders it for the current UI and
  leaves ordinary strings, such as worker output and node names, untouched.
- Write each lookup key as a complete string literal in the panel code.
  Remove obsolete keys in every catalog when retiring a control. The tests
  detect unused keys, missing entries and duplicate dictionary keys. When
  adding a helper for static captions or form rows, include its name in
  `CAPTION_CALLS` in `Tests/Maya/languages_test.py`.
- Keep placeholders, units such as `mm`, `N/m`, `Pa`, `m/s²` and `g/m²`,
  and the meaning of numerical limits intact. Keep node names, attribute names,
  commands, filenames and cache identifiers out of translation lookups.
- When displaying an error, use the worker state to distinguish cancellation
  from failure. Translate known messages at the point of display. Keep the
  original technical log available for troubleshooting.
- For right-to-left text, the UI keeps the sign, number and Latin unit together.
  Store plain templates in the catalog. Use `left_to_right()` on a numeric
  run built outside a template, such as a list of triangle vertex indices.
- For a new language, add its native name and code to the registry, create
  `locales/<code>.py` using lowercase and underscores, and add the code to the
  launcher's `-Language` options. Include locale aliases and direction if needed.
- The root README is English. Other editions live in `Docs/Readme/`. For a
  new language, add its README and link it from that folder's index. Keep
  examples, code blocks, commands, links and section order in sync. Link
  to files relative to the translated README's directory.
- After staging each module, run `ctest --preset maya2022 -R "^maya\.languages$"`
  or `ctest --preset maya2025 -R "^maya\.languages$"`
  to check the catalogs and all README editions. It compares command examples,
  panel names, key button captions, measurements and links, including section
  anchors in the referenced guides. Run
  `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2022 -Suite Languages`
  and repeat with `-MayaVersion 2025`. Each run checks language switching,
  layout, scene identity and preference persistence.
  The `Clip`, `Maps` and `Atlas` GUI suites change language during actual
  reviews. Use `PoseFit` with a prepared verified sleeve demo for the
  single-frame workflow. Exercise a narrow dock and Maya UI scaling at
  100%, 150% and 200%.
