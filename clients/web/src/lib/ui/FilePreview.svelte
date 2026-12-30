<script lang="ts">
  import Download from "@lucide/svelte/icons/download";
  import ExternalLink from "@lucide/svelte/icons/external-link";
  import type { UploadedFile } from "$lib/api/types";
  import { useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { describe } from "$lib/notices";

  // A file from the user's conversations: shown when the browser can (images, audio and video inline; PDFs and plain text
  // in a new tab) and saved with Download. It's fetched with the app's credentials, then kept as a local URL.
  let { file }: { file: UploadedFile } = $props();
  const { client } = useDaemon();
  let url = $state("");
  let error = $state("");
  const image = $derived(file.media_type.startsWith("image/"));
  // A tab opens the file as this app's page, so only types that can't run scripts there (not HTML or
  // SVG); images show inline instead, where scripts never run.
  const video = $derived(file.media_type.startsWith("video/"));
  const audio = $derived(file.media_type.startsWith("audio/"));
  const viewable = $derived(/^(audio|video)\/|^(text\/plain|application\/pdf)$/.test(file.media_type));

  // By its path: the same file listed again (its list was read again) isn't fetched again.
  const path = $derived(file.path);
  $effect(() => {
    let local = "";
    url = error = "";
    client.files
      .content({ path })
      .then((blob) => (url = local = URL.createObjectURL(blob)))
      .catch((e) => (error = describe(e)));
    return () => local && URL.revokeObjectURL(local);
  });
</script>

{#if error}
  <p class="error-text">{error}</p>
{:else if url}
  {#if image}<img class="preview" src={url} alt={file.name} />
  {:else if video}<!-- svelte-ignore a11y_media_has_caption --><video class="preview" src={url} controls preload="metadata"></video>
  {:else if audio}<audio class="audio" src={url} controls preload="metadata"></audio>{/if}
  <div class="actions">
    {#if viewable && !image && !video && !audio}
      <a class="btn btn--neutral btn--sm" href={url} target="_blank" rel="noreferrer"><ExternalLink size={14} />{t("common.open")}</a>
    {/if}
    <a class="btn btn--primary btn--sm" href={url} download={file.name}><Download size={14} />{t("common.download")}</a>
  </div>
{:else}
  <p class="text-meta">{t("common.loading")}</p>
{/if}

<style>
  .preview {
    max-width: 100%;
    max-height: 320px;
    border-radius: var(--radius-sm);
    object-fit: contain;
  }
  .audio {
    width: 100%;
  }
  .actions {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
  }
</style>
