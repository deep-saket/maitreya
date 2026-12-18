import { describe, expect, it } from "vitest";
import {
  parseVariables,
  templateVariables,
  visibleResponses,
  type ResponseRecord,
} from "./studioTypes";

describe("studio contracts", () => {
  it("extracts unique plain template variables without evaluating expressions", () => {
    expect(
      templateVariables("{{question}} {{ question }} {{context}} {{x.run()}}"),
    ).toEqual(["question", "context"]);
  });
  it("rejects variable arrays and accepts a JSON object", () => {
    expect(() => parseVariables("[]")).toThrow("JSON object");
    expect(() => parseVariables("null")).toThrow("JSON object");
    expect(parseVariables('{"question":"A synthetic question"}')).toEqual({
      question: "A synthetic question",
    });
  });
  it("hides provisional engagement only on explicit selection", () => {
    const records = [
      { response_type: "PROVISIONAL_ENGAGEMENT" },
      { response_type: "GROUNDED_ANSWER" },
    ] as ResponseRecord[];
    expect(
      visibleResponses(records, false).map(
        (response) => response.response_type,
      ),
    ).toEqual(["GROUNDED_ANSWER"]);
    expect(visibleResponses(records, true)).toHaveLength(2);
  });
});
