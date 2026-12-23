// A gate sits after a step: gate 1 is between steps 1 and 2 (zero-based).
function createRun(stepCount, gates) {
  const run = { step: 0, phase: "running", gates: new Set(gates) };

  function advance() {
    run.step += 1;
    run.phase = "running";
  }

  run.finishStep = () => {
    if (run.phase !== "running") return;
    if (run.step === stepCount - 1) run.phase = "done";
    else if (run.gates.has(run.step)) run.phase = "paused";
    else advance();
  };
  run.approve = () => {
    if (run.phase === "paused") advance();
  };
  run.toggleGate = (index) => {
    if (!run.gates.delete(index)) run.gates.add(index);
    // Nothing is left to wait for once the closed gate is gone.
    if (run.phase === "paused" && !run.gates.has(run.step)) advance();
  };
  run.restart = () => {
    run.step = 0;
    run.phase = "running";
  };
  run.stepState = (index) => {
    if (index < run.step || run.phase === "done") return "done";
    if (index > run.step) return "queued";
    return run.phase === "paused" ? "done" : "running";
  };
  run.gateState = (index) => {
    if (!run.gates.has(index)) return "off";
    if (run.phase === "paused" && index === run.step) return "waiting";
    return index < run.step || run.phase === "done" ? "open" : "closed";
  };
  return run;
}

function startRunDemo(root) {
  const STEP_MS = 1100;
  const steps = [...root.querySelectorAll(".track-step")];
  const gates = [...root.querySelectorAll(".track-gate button")];
  const status = root.querySelector(".run-status");
  const action = root.querySelector(".run-action");
  const initial = gates.flatMap((gate, index) => gate.getAttribute("aria-pressed") === "true" ? [index] : []);
  const run = createRun(steps.length, initial);
  let timer;

  function render() {
    steps.forEach((step, index) => { step.dataset.state = run.stepState(index); });
    gates.forEach((gate, index) => {
      gate.dataset.state = run.gateState(index);
      gate.setAttribute("aria-pressed", String(run.gates.has(index)));
    });

    const name = steps[run.step].dataset.name;
    if (run.phase === "paused") {
      status.textContent = `Paused after ${name}. ${steps[run.step].dataset.question}`;
      action.textContent = "Approve";
    } else if (run.phase === "done") {
      status.textContent = "Run complete. The changes are ready for your code review.";
      action.textContent = "Run again";
    } else {
      status.textContent = `Agent working on ${name}.`;
      action.textContent = "Working";
    }
    action.setAttribute("aria-disabled", String(run.phase === "running"));
    root.dataset.phase = run.phase;
  }

  function update() {
    render();
    clearTimeout(timer);
    if (run.phase === "running") {
      timer = setTimeout(() => { run.finishStep(); update(); }, STEP_MS);
    }
  }

  // Stay quiet for screen readers until the visitor starts using the demo.
  function interact(change) {
    status.setAttribute("role", "status");
    change();
  }

  gates.forEach((gate, index) => {
    gate.disabled = false;
    gate.addEventListener("click", () => interact(() => {
      const { step, phase } = run;
      run.toggleGate(index);
      // Placing a gate elsewhere must not restart the step in progress.
      if (run.step === step && run.phase === phase) render();
      else update();
    }));
  });
  action.hidden = false;
  action.addEventListener("click", () => {
    if (run.phase === "running") return;
    interact(() => {
      if (run.phase === "paused") run.approve();
      else run.restart();
      update();
    });
  });

  if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
    run.step = initial[0] ?? 0;
    run.phase = initial.length ? "paused" : "running";
  }
  update();
}

const runDemo = document.querySelector("[data-run-demo]");
if (runDemo) startRunDemo(runDemo);
