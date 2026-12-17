The app's translations: es.json (Spanish) and pt.json (Portuguese), each {English text: its
translation}; keep.json lists the app's own texts (one without a translation shows as it is).
Made from the translators' CSV (kept outside the repo, in texts/) with:

    py -3.14 tools/import_translations.py <the filled-in CSV>

Machine translations from DeepL's .docx files go into that CSV first:

    py -3.14 tools/deepl_files.py read <the .docx> <es|pt>

See imagine_overlay/i18n.py for how they are used.
