import UserRound from "@lucide/svelte/icons/user-round";
import { render } from "svelte/server";
import { describe, expect, it } from "vitest";
import ProfileSection from "./ProfileSection.svelte";

describe("ProfileSection", () => {
  it("is a card named after its section, with its items and how many of the most it has", () => {
    const { body } = render(ProfileSection, {
      props: { name: "goals", items: ["run a marathon"], Icon: UserRound, onsave: async () => {} },
    });
    expect(body).toMatch(/<lo9i-card[^>]* name="profile-goals"/);
    expect(body).toContain("run a marathon");
    expect(body).toContain("1/8");
  });
});
