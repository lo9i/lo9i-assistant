<script lang="ts">
  import File from "@lucide/svelte/icons/file";
  import FileHeadphone from "@lucide/svelte/icons/file-headphone";
  import FileImage from "@lucide/svelte/icons/file-image";
  import FilePlay from "@lucide/svelte/icons/file-play";
  import FileText from "@lucide/svelte/icons/file-text";
  import type { UploadedFile } from "$lib/api/types";
  import { useDaemon } from "$lib/daemon.svelte";

  // A file in a list: an image small, any other by its type's icon. An image is fetched once it's near sight, with the
  // app's credentials, so a long list doesn't load them all; one that can't be shown keeps its icon.
  let { file }: { file: UploadedFile } = $props();
  const { client } = useDaemon();
  let box = $state<HTMLElement>();
  let near = $state(false);
  let url = $state("");

  const path = $derived(file.path);
  const image = $derived(file.media_type.startsWith("image/"));
  const Icon = $derived.by(() => {
    if (image) return FileImage;
    if (file.media_type.startsWith("audio/")) return FileHeadphone;
    if (file.media_type.startsWith("video/")) return FilePlay;
    return /^text\/|^application\/pdf$/.test(file.media_type) ? FileText : File;
  });

  $effect(() => {
    if (!box || !image || near) return;
    const observer = new IntersectionObserver(([entry]) => (near ||= entry.isIntersecting), { rootMargin: "200px" });
    observer.observe(box);
    return () => observer.disconnect();
  });

  $effect(() => {
    if (!near) return;
    let gone = false;
    let local = "";
    client.files.content({ path }).then(
      (blob) => {
        if (!gone) url = local = URL.createObjectURL(blob);
      },
      () => {},
    );
    return () => {
      gone = true;
      url = "";
      if (local) URL.revokeObjectURL(local);
    };
  });
</script>

<span class="thumb" bind:this={box}>
  {#if url}<img src={url} alt="" onerror={() => (url = "")} />{:else}<Icon size={16} aria-hidden="true" />{/if}
</span>

<style>
  /* As a file attached in the message box. */
  .thumb {
    display: grid;
    place-items: center;
    flex: none;
    width: 38px;
    height: 38px;
    overflow: hidden;
    border-radius: var(--radius-sm);
    background: var(--color-bg-hover-ghost);
    color: var(--color-text-muted);
  }
  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
</style>
