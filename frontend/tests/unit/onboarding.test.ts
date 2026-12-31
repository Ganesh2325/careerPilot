import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  clampStep,
  initialStep,
  isLastStep,
  nextStep,
  ONBOARDING_STEP_COUNT,
  ONBOARDING_STEPS,
  furthestOpenStep,
  missingFor,
  previousStep,
  progressPercent,
  stepByNumber,
  stepToPersist,
} from "../../lib/onboarding.ts";

describe("onboarding steps", () => {
  it("defines nine numbered steps matching the backend range", () => {
    assert.equal(ONBOARDING_STEP_COUNT, 9);
    assert.deepEqual(
      ONBOARDING_STEPS.map((s) => s.number),
      [1, 2, 3, 4, 5, 6, 7, 8, 9],
    );
    assert.equal(stepByNumber(1).id, "basics");
  });

  it("clamps and navigates within bounds", () => {
    assert.equal(clampStep(0), 1);
    assert.equal(clampStep(12), 9);
    assert.equal(clampStep(Number.NaN), 1);
    assert.equal(clampStep(4.7), 4);
    assert.equal(nextStep(9), 9);
    assert.equal(previousStep(1), 1);
    assert.equal(nextStep(3), 4);
    assert.ok(isLastStep(9));
    assert.ok(!isLastStep(8));
  });

  it("resumes from the saved step, or the end once completed", () => {
    assert.equal(initialStep(4, false), 4);
    assert.equal(initialStep(4, true), 9);
    assert.equal(initialStep(0, false), 1);
  });

  it("never moves the saved pointer backwards", () => {
    assert.equal(stepToPersist(5, 3), 5);
    assert.equal(stepToPersist(5, 6), 6);
  });

  it("reports progress from 0 to 100", () => {
    assert.equal(progressPercent(1), 0);
    assert.equal(progressPercent(5), 50);
    assert.equal(progressPercent(9), 100);
  });
});

describe("required onboarding details", () => {
  it("blocks every step after the first unfinished one", () => {
    assert.equal(furthestOpenStep({ basics: ["Phone"] }), 1);
    assert.equal(furthestOpenStep({ basics: [], resume: [], companies: ["Industries"] }), 6);
    assert.equal(furthestOpenStep({}), 9);
  });

  it("lists what the current step still needs", () => {
    assert.deepEqual(missingFor({ basics: ["Phone"] }, 1), ["Phone"]);
    assert.deepEqual(missingFor(undefined, 1), []);
  });
});
