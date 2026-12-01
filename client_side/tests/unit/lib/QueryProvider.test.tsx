/**
 * Component tests for QueryProvider.
 * A small sample component loads data with useQuery through the real
 * provider. The query function is a fake, so no network is used.
 */
import { useQuery } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { QueryProvider } from "@/lib/QueryProvider";

/**
 * Sample component that loads one value with useQuery and shows
 * "Loading" until the value is there.
 *
 * @param props - The component props.
 * @param props.loadSampleAnswer - The fake query function.
 * @returns The loading text or the loaded value.
 */
function SampleQueryView({
  loadSampleAnswer,
}: {
  loadSampleAnswer: () => Promise<string>;
}) {
  const sampleQuery = useQuery({
    queryKey: ["sample-answer"],
    queryFn: loadSampleAnswer,
  });

  // isPending is true until the first value is loaded.
  if (sampleQuery.isPending) {
    return <p>Loading</p>;
  }
  return <p>{sampleQuery.data}</p>;
}

describe("QueryProvider", () => {
  it("test_render_query_provider_shows_children_when_rendered", () => {
    // Act
    render(
      <QueryProvider>
        <p>Child content</p>
      </QueryProvider>,
    );

    // Assert
    expect(screen.getByText("Child content")).toBeDefined();
  });

  it("test_render_query_provider_shows_loaded_data_when_sample_query_succeeds", async () => {
    // Arrange
    const loadSampleAnswer = vi.fn().mockResolvedValue("Sample answer");

    // Act
    render(
      <QueryProvider>
        <SampleQueryView loadSampleAnswer={loadSampleAnswer} />
      </QueryProvider>,
    );

    // Assert
    expect(screen.getByText("Loading")).toBeDefined();
    expect(await screen.findByText("Sample answer")).toBeDefined();
    expect(loadSampleAnswer).toHaveBeenCalledTimes(1);
  });
});
