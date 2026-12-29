// The code editor (CodeMirror 6) the folder panel edits a file in (ui/chat/folder/FileEditor.svelte), with only what it
// uses: the languages, the keys, the look, from the app's own colors (app.css). It's loaded with the first file opened,
// so the rest of the app doesn't carry it.
import { defaultKeymap, history, historyKeymap, indentWithTab } from "@codemirror/commands";
import { css } from "@codemirror/lang-css";
import { html } from "@codemirror/lang-html";
import { javascript } from "@codemirror/lang-javascript";
import { json } from "@codemirror/lang-json";
import { markdown } from "@codemirror/lang-markdown";
import { python } from "@codemirror/lang-python";
import { yaml } from "@codemirror/lang-yaml";
import { bracketMatching, HighlightStyle, indentOnInput, indentUnit, StreamLanguage, syntaxHighlighting } from "@codemirror/language";
import { shell } from "@codemirror/legacy-modes/mode/shell";
import { highlightSelectionMatches, openSearchPanel, search, searchKeymap } from "@codemirror/search";
import { Compartment, EditorState, type Extension } from "@codemirror/state";
import {
  drawSelection,
  EditorView,
  highlightActiveLine,
  highlightActiveLineGutter,
  highlightSpecialChars,
  keymap,
  lineNumbers,
} from "@codemirror/view";
import { tags } from "@lezer/highlight";

const sh = () => StreamLanguage.define(shell);
const js = () => javascript({ jsx: true });
const ts = () => javascript({ typescript: true });
const LANGUAGES: Record<string, () => Extension> = {
  ...{ py: python, pyi: python },
  ...{ js, jsx: js, mjs: js, cjs: js, ts, mts: ts, cts: ts, tsx: () => javascript({ jsx: true, typescript: true }) },
  ...{ json, jsonc: json, webmanifest: json },
  ...{ html, htm: html, svelte: html, vue: html, css },
  ...{ md: markdown, markdown, yaml, yml: yaml },
  ...{ sh, bash: sh, zsh: sh, bashrc: sh, zshrc: sh, profile: sh, env: sh },
};

/** By the file's extension (a dotfile's name counts as one), else a script by its first line. */
function languageOf(name: string, text: string): Extension {
  const extension = name.toLowerCase().split(".").pop() ?? "";
  if (name.includes(".") && Object.hasOwn(LANGUAGES, extension)) return LANGUAGES[extension]();
  return /^#!.*\b(ba|z|da)?sh\b/.test(text) ? sh() : /^#!.*\bpython/.test(text) ? python() : [];
}

/** What the file indents with: a tab, or as many spaces as its first indented line, else the language's usual. */
function indentOf(name: string, text: string): string {
  const found = /^(\t| {2,8})(?=[^\s*])/m.exec(text)?.[1];
  return found ?? (/\.pyi?$/i.test(name) ? "    " : "  ");
}

const TINT = "color-mix(in srgb, var(--color-text-primary) 4%, transparent)";

const look = EditorView.theme({
  "&": { height: "100%", color: "var(--color-text-primary)", backgroundColor: "transparent", fontSize: "var(--font-size-xs)" },
  "&.cm-focused": { outline: "none" },
  ".cm-scroller": { fontFamily: "var(--font-mono)", lineHeight: "1.55" },
  ".cm-content": { caretColor: "var(--color-text-primary)", padding: "8px 0" },
  ".cm-cursor": { borderLeftColor: "var(--color-text-primary)" },
  ".cm-gutters": { backgroundColor: "transparent", color: "var(--color-text-faint)", border: "0", paddingLeft: "6px" },
  ".cm-activeLine, .cm-activeLineGutter": { backgroundColor: TINT },
  "&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, .cm-selectionBackground": {
    backgroundColor: "color-mix(in srgb, var(--color-accent) 24%, transparent)",
  },
  ".cm-panels": { backgroundColor: "transparent", color: "inherit" },
  ".cm-panels-top": { borderBottom: "1px solid var(--color-border)" },
  ".cm-panel.cm-search": { padding: "8px 36px 8px 12px", fontFamily: "var(--font-family)" },
  ".cm-panel.cm-search input.cm-textfield": {
    width: "160px",
    padding: "4px 8px",
    margin: "2px 6px 2px 0",
    fontSize: "var(--font-size-xs)",
    border: "1px solid var(--color-border)",
    borderRadius: "var(--radius-sm)",
    backgroundColor: TINT,
  },
  ".cm-panel.cm-search button.cm-button": {
    padding: "5px 9px",
    margin: "2px 4px 2px 0",
    fontSize: "var(--font-size-xs)",
    backgroundImage: "none",
    backgroundColor: "transparent",
    border: "1px solid var(--color-border)",
    borderRadius: "var(--radius-sm)",
  },
  ".cm-panel.cm-search label": { display: "inline-flex", alignItems: "center", gap: "4px", margin: "0 8px 0 2px" },
  ".cm-panel.cm-search input[type=checkbox]": { margin: "0" },
  ".cm-panel.cm-search button[name=close]": { top: "8px", right: "10px", padding: "2px 8px" },
});

const colors = HighlightStyle.define([
  { tag: [tags.keyword, tags.modifier, tags.operatorKeyword], color: "var(--code-keyword)" },
  { tag: [tags.string, tags.special(tags.string), tags.regexp, tags.attributeValue], color: "var(--code-string)" },
  { tag: [tags.number, tags.bool, tags.null, tags.atom, tags.unit, tags.color], color: "var(--code-number)" },
  { tag: [tags.comment, tags.meta], color: "var(--color-text-faint)" },
  {
    tag: [tags.function(tags.variableName), tags.function(tags.propertyName), tags.definition(tags.variableName)],
    color: "var(--code-name)",
  },
  { tag: [tags.typeName, tags.className, tags.tagName, tags.namespace, tags.standard(tags.variableName)], color: "var(--code-type)" },
  { tag: [tags.propertyName, tags.attributeName, tags.labelName], color: "var(--code-name)" },
  { tag: tags.heading, color: "var(--code-keyword)", fontWeight: "600" },
  { tag: [tags.link, tags.url], color: "var(--code-string)", textDecoration: "underline" },
  { tag: tags.strong, fontWeight: "600" },
  { tag: tags.emphasis, fontStyle: "italic" },
]);

/** Where the user is in a file: its cursor and how far it's scrolled. */
export type Place = { cursor: number; top: number };

export type CodeEditor = {
  /** Whether its text differs from what was last saved. */
  changed: () => boolean;
  focused: () => boolean;
  focus: () => void;
  find: () => void;
  /** Replaces its text as an edit of the user's: not saved. */
  edit: (text: string) => void;
  setDark: (dark: boolean) => void;
  place: () => Place;
  destroy: () => void;
  /** The text as it goes to the file, and `done`, to call once it's there: what was typed meanwhile is still unsaved. */
  toSave: () => { text: string; done: () => void };
};

type Options = {
  parent: HTMLElement;
  /** The file's name, which says its language. */
  name: string;
  text: string;
  /** What a screen reader calls it. */
  label: string;
  dark: boolean;
  readOnly?: boolean;
  /** Where to show it from: the start without one. */
  at?: Place;
  /** CodeMirror's own words in the app's language. */
  phrases: Record<string, string>;
  /** Told, on each edit, whether the text differs from what was last saved. */
  onchange: (changed: boolean) => void;
  /** Ctrl/Cmd+S was pressed. */
  onsave: () => void;
};

/** An editor in `parent` with a file's text. */
export function createEditor({ parent, name, text, label, dark, readOnly = false, at, phrases, onchange, onsave }: Options): CodeEditor {
  // CodeMirror breaks lines at any line ending and joins them with \n. A file that ends all of them with \r\n gets them
  // back on saving; one that mixes them keeps its \r as characters, so saving changes only what the user did.
  const windows = text.includes("\r") && !/\r(?!\n)|(^|[^\r])\n/.test(text);
  const mixed = text.includes("\r") && !windows;
  const theme = new Compartment();
  const view = new EditorView({
    parent,
    state: EditorState.create({
      doc: text,
      extensions: [
        mixed ? EditorState.lineSeparator.of("\n") : [],
        theme.of(EditorView.darkTheme.of(dark)),
        EditorState.readOnly.of(readOnly),
        EditorState.phrases.of(phrases),
        EditorView.contentAttributes.of({ "aria-label": label }),
        indentUnit.of(indentOf(name, text)),
        lineNumbers(),
        highlightActiveLineGutter(),
        highlightSpecialChars(),
        history(),
        drawSelection(),
        indentOnInput(),
        bracketMatching(),
        highlightActiveLine(),
        highlightSelectionMatches(),
        search({ top: true }),
        keymap.of([
          { key: "Mod-s", preventDefault: true, run: () => (onsave(), true) },
          ...searchKeymap,
          ...historyKeymap,
          ...defaultKeymap,
          indentWithTab,
        ]),
        look,
        syntaxHighlighting(colors),
        languageOf(name, text),
        EditorView.updateListener.of((update) => update.docChanged && onchange(changed())),
      ],
    }),
  });
  let saved = view.state.doc;
  const changed = () => !view.state.doc.eq(saved);
  if (at) {
    view.dispatch({ selection: { anchor: Math.min(at.cursor, view.state.doc.length) } });
    view.scrollDOM.scrollTop = at.top;
  }
  return {
    changed,
    focused: () => view.hasFocus,
    focus: () => view.focus(),
    find: () => openSearchPanel(view),
    edit: (to) => view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: view.state.toText(to) } }),
    setDark: (on) => view.dispatch({ effects: theme.reconfigure(EditorView.darkTheme.of(on)) }),
    place: () => ({ cursor: view.state.selection.main.head, top: view.scrollDOM.scrollTop }),
    destroy: () => view.destroy(),
    toSave() {
      const doc = view.state.doc;
      const lines = doc.toString();
      return {
        text: windows ? lines.replaceAll("\n", "\r\n") : lines,
        done: () => {
          saved = doc;
          onchange(changed());
        },
      };
    },
  };
}
