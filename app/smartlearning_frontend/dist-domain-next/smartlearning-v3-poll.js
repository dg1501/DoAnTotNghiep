/* Only intercept the student assessment endpoint, not chapter/history/grades. */
(() => {
  const fetchOriginal = window.fetch.bind(window);
  const active = new Map();
  let seq = 0;
  function draw() {
    const id = "student-v3-progress";
    let box = document.getElementById(id);
    if (!active.size) { if (box) box.remove(); return; }
    if (!box) {
      box = document.createElement("p");
      box.id = id;
      box.role = "status";
      Object.assign(box.style, {position:"fixed",bottom:"18px",right:"18px",margin:"0",
        zIndex:"9999",padding:"12px 16px",borderRadius:"8px",background:"#172554",
        color:"white",maxWidth:"min(430px, 85vw)",font:"14px system-ui"});
      document.body.appendChild(box);
    }
    box.textContent = Array.from(active.values()).at(-1);
  }
  function delay(signal) {
    return new Promise((resolve, reject) => {
      if (signal?.aborted) { reject(signal.reason); return; }
      const abort = () => { clearTimeout(timer); reject(signal.reason); };
      const timer = setTimeout(() => { signal?.removeEventListener("abort", abort); resolve(); }, 2000);
      signal?.addEventListener("abort", abort, {once:true});
    });
  }
  window.fetch = async function(input, init) {
    let url;
    try { url = new URL(input instanceof Request ? input.url : input, location.href); }
    catch { return fetchOriginal(input, init); }
    const method = (init?.method || (input instanceof Request ? input.method : "GET")).toUpperCase();
    const sameBackend = url.origin === location.origin;
    if (!sameBackend || method !== "GET" || url.pathname !== "/api/me/assessment")
      return fetchOriginal(input, init);
    const headers = new Headers(init?.headers ?? (input instanceof Request ? input.headers : undefined));
    headers.set("X-SmartLearning-V3", "poll-v1");
    const signal = init?.signal ?? (input instanceof Request ? input.signal : undefined);
    let res = await fetchOriginal(input, {...init, headers});
    if (res.status !== 202) return res;
    const busy = ++seq;
    try {
      const poll = new URL(url);
      while (res.status === 202) {
        const task = await res.json();
        if (!task.v3_job) throw new Error("Phản hồi tác vụ V3 không hợp lệ.");
        active.set(busy, task.detail || "Đang chờ V3.");
        draw();
        poll.searchParams.set("v3_job", task.v3_job);
        await delay(signal);
        const opts = {...init, method:"GET", headers, signal, cache:"no-store"};
        if (input instanceof Request && opts.credentials === undefined) opts.credentials = input.credentials;
        res = await fetchOriginal(poll, opts);
      }
      return res;
    } finally {
      active.delete(busy);
      draw();
    }
  };
})();
