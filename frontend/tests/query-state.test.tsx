/**
 * QueryState keeps loaded data on screen when a background refetch fails.
 */
import { useQuery } from "@tanstack/react-query";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { fromResponse } from "../src/api/errors";
import { QueryState } from "../src/components/QueryState";
import { renderWithProviders } from "./render";

const LOADED = "התמלול נטען";
/** Fetches so far; kept outside the component so a re-render does not reset it. */
let calls = 0;

/**
 * A query that loads once and fails with a 404 (not retried) on every refetch.
 *
 * @returns The query in a QueryState, plus a button that refetches it.
 */
function FlakyView() {
  const query = useQuery({
    queryKey: ["flaky"],
    queryFn: async () => {
      calls += 1;
      if (calls > 1) throw fromResponse(404, { detail: "gone" });
      return LOADED;
    },
  });
  return (
    <>
      <button type="button" onClick={() => void query.refetch()}>
        refetch
      </button>
      <QueryState query={query}>{(data) => <p>{data}</p>}</QueryState>
    </>
  );
}

describe("QueryState", () => {
  beforeEach(() => {
    calls = 0;
  });

  it("keeps the content and shows the error above it when a refetch fails", async () => {
    renderWithProviders(<FlakyView />);
    expect(await screen.findByText(LOADED)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "refetch" }));

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByText(LOADED)).toBeInTheDocument();
  });
});
