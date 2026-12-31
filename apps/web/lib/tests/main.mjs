if (process.argv[2] === "console") {
  await import("../../app/console/tests.mjs");
} else {
  await import("./verify.mjs");
}
