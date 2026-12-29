<script lang="ts">
  import Download from "@lucide/svelte/icons/download";
  import { onDestroy, untrack } from "svelte";
  import type { FilePreview, UploadedFile } from "$lib/api/types";
  import { useDaemon } from "$lib/daemon.svelte";
  import { size, source } from "$lib/files";
  import { t } from "$lib/i18n.svelte";
  import { describe } from "$lib/notices";
  import FileEditor from "../folder/FileEditor.svelte";

  // A file attached in the conversation, in its tab in the chat's place (ui/chat/FileTabs.svelte): an image, a PDF, audio
  // or video in place, any other in the app's editor, only to read, when it's text (a page's source, never the page).
  // It's fetched with the app's credentials the first time it shows, then kept as a local URL, which Download saves.
  type Props = { file: UploadedFile; hidden?: boolean };
  let { file, hidden = false }: Props = $props();
  const { client, notices } = useDaemon();
  // As much as the editor shows of a folder's file (core/handed_folder/saving.py).
  const MAX_TEXT = 1024 * 1024;
  const PDF = "application/pdf";

  type Shown = "image" | "pdf" | "audio" | "video" | "text";
  const kind = $derived.by((): Shown => {
    if (file.media_type === PDF) return "pdf";
    const [type] = file.media_type.split("/");
    return type === "image" || type === "audio" || type === "video" ? type : "text";
  });
  let url = $state("");
  let text = $state.raw<FilePreview | null>(null);
  let error = $state("");
  // The browser can't show it: not a type it knows, or not text.
  let unreadable = $state(false);
  let asked = false;
  let gone = false;

  $effect(() => {
    if (!hidden && !asked) untrack(() => void load());
  });
  onDestroy(() => {
    gone = true;
    if (url) URL.revokeObjectURL(url);
  });

  async function load(): Promise<void> {
    asked = true;
    try {
      const content = await client.files.content({ path: file.path });
      const found = kind === "text" ? await asText(content) : null;
      if (gone) return;
      text = found;
      unreadable = kind === "text" && !found;
      // In a frame, only ever as a PDF, whatever it holds.
      url = URL.createObjectURL(kind === "pdf" ? new Blob([content], { type: PDF }) : content);
    } catch (e) {
      error = describe(e);
      asked = false;
    }
  }

  /** Null when it isn't text. Without a version, the editor only shows it. */
  async function asText(content: Blob): Promise<FilePreview | null> {
    const truncated = content.size > MAX_TEXT;
    const bytes = await content.slice(0, MAX_TEXT).arrayBuffer();
    try {
      // `stream`: its start may end in the middle of a character.
      const found = new TextDecoder("utf-8", { fatal: true }).decode(bytes, { stream: truncated });
      return found.includes("\0") ? null : { path: file.name, size: content.size, text: found, truncated, version: "" };
    } catch {
      return null;
    }
  }
</script>

<section class="file" aria-label={file.name}>
  <header>
    <span class="name" title={file.name}>{file.name}</span>
    <span class="text-caption">{file.tool ? `${source(file)} · ` : ""}{size(file.size)}</span>
    {#if url}
      <a class="btn btn--neutral btn--sm" href={url} download={file.name}><Download size={14} />{t("common.download")}</a>
    {/if}
  </header>
  {#if error}
    <p class="note error-text">{error}</p>
  {:else if unreadable}
    <p class="note text-meta">{t("handedFolder.notPreviewable")}</p>
  {:else if !url}
    <p class="note text-caption">{t("common.loading")}</p>
  {:else if kind === "image"}
    <div class="media"><img src={url} alt={file.name} onerror={() => (unreadable = true)} /></div>
  {:else if kind === "pdf"}
    <iframe src={url} title={file.name}></iframe>
  {:else if kind === "audio"}
    <div class="media"><audio src={url} controls onerror={() => (unreadable = true)}></audio></div>
  {:else if kind === "video"}
    <!-- svelte-ignore a11y_media_has_caption: the user's own file, which has none to give -->
    <div class="media"><video src={url} controls onerror={() => (unreadable = true)}></video></div>
  {:else if text}
    {#if text.truncated}<p class="note text-caption">{t("handedFolder.truncated", { size: size(text.size) })}</p>{/if}
    <FileEditor
      folder={`attachment:${file.path}`}
      preview={text}
      error=""
      unsaved={false}
      saving={false}
      onsave={() => Promise.reject(new Error("An attachment is only read."))}
      onsaved={() => {}}
      onreload={() => {}}
      onproblem={(e) => notices.report(e)}
      onkept={() => {}}
    />
  {/if}
</section>

<style>
  /* As a folder's file (folder/FileText.svelte). */
  .file {
    display: flex;
    flex-direction: column;
    flex: 1;
    min-height: 0;
  }
  header {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 0 4px 6px;
  }
  .name {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-weight: 600;
  }
  .note {
    margin: 0;
    padding: 4px 8px;
  }
  .media {
    display: grid;
    flex: 1;
    place-items: center;
    min-height: 0;
  }
  img,
  video {
    max-width: 100%;
    max-height: 100%;
    min-height: 0;
    border-radius: var(--radius-sm);
    object-fit: contain;
  }
  audio {
    width: min(100%, 520px);
  }
  iframe {
    flex: 1;
    min-height: 0;
    border: 0;
    border-radius: var(--radius-sm);
  }
</style>
