import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  ApiError,
  apiErrorFromBody,
  errorMessage,
  fieldErrorsFromDetails,
  flattenMessages,
  isApiError,
  networkError,
} from "../../lib/api/errors.ts";

describe("apiErrorFromBody", () => {
  it("reads code, message and details", () => {
    const error = apiErrorFromBody(422, {
      error: { code: "type_mismatch", message: "Mismatch.", details: null },
    });
    assert.ok(isApiError(error));
    assert.equal(error.status, 422);
    assert.equal(error.code, "type_mismatch");
    assert.equal(error.message, "Mismatch.");
    assert.equal(error.details, null);
  });

  it("falls back when fields are missing or the body is not an envelope", () => {
    assert.equal(
      apiErrorFromBody(429, { error: {} }).message,
      "Too many requests. Wait a moment and try again.",
    );
    assert.equal(apiErrorFromBody(418, "teapot").code, "http_418");
    assert.equal(apiErrorFromBody(418, undefined).message, "Request failed.");
  });
});

describe("fieldErrorsFromDetails", () => {
  it("maps DRF field errors and non_field_errors", () => {
    assert.deepEqual(
      fieldErrorsFromDetails({ email: ["Enter a valid email address."], non_field_errors: ["Nope."] }),
      { email: ["Enter a valid email address."], _form: ["Nope."] },
    );
  });

  it("flattens nested serializer errors with dotted names", () => {
    assert.deepEqual(
      fieldErrorsFromDetails({ payload: { end: ["Bad date."], bullets: { "0": ["Too long."] } } }),
      {
        "payload.end": ["Bad date."],
        "payload.bullets.0": ["Too long."],
      },
    );
  });

  it("treats lists and strings as form-level errors", () => {
    assert.deepEqual(fieldErrorsFromDetails(["This password is too common."]), {
      _form: ["This password is too common."],
    });
    assert.deepEqual(fieldErrorsFromDetails("Oops"), { _form: ["Oops"] });
    assert.deepEqual(fieldErrorsFromDetails(null), {});
  });
});

describe("messages", () => {
  it("flattens any details value", () => {
    assert.deepEqual(flattenMessages({ a: ["x"], b: { c: "y" } }), ["x", "y"]);
  });

  it("produces readable messages for any thrown value", () => {
    assert.equal(errorMessage(new ApiError(400, "c", "Server says no.")), "Server says no.");
    assert.equal(errorMessage(new Error("plain")), "plain");
    assert.equal(errorMessage(42), "Something went wrong.");
  });

  it("distinguishes aborts from network failures", () => {
    const abort = new Error("aborted");
    abort.name = "AbortError";
    assert.equal(networkError(abort).code, "aborted");
    assert.equal(networkError(new TypeError("x")).code, "network_error");
  });
});
