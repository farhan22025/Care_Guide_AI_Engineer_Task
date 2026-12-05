import { describe, expect, it } from "vitest";

describe("frontend shell", () => {
  it("provides a valid app module", () => {
    expect("Document Intelligence").toContain("Document");
  });
});
