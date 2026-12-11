// Open the selected experiment in DSH's native workspace and session UI.
window.__ModuleLoader__.load({
  id: "trading-experiment-workspace",
  factory: () => {
    const inject = ["workspaces", "sessions", "uiWorkspace", "layout"];

    function waitForLists(workspaces, sessions, signal) {
      return new Promise((resolve, reject) => {
        function check() {
          const workspaceList = workspaces.getSnapshot();
          const sessionList = sessions.getSnapshot();
          if (workspaceList.phase === "ready" && sessionList.phase === "ready") {
            done();
            resolve({workspaceList, sessionList});
          }
        }
        function done() {
          offWorkspaces();
          offSessions();
          signal.removeEventListener("abort", abort);
        }
        function abort() {
          done();
          reject(signal.reason);
        }
        const offWorkspaces = workspaces.subscribe(check);
        const offSessions = sessions.subscribe(check);
        signal.addEventListener("abort", abort, {once: true});
        if (signal.aborted) abort();
        else check();
      });
    }

    function scopeSidebar(style, workspace) {
      const visible = [
        `workspace:${workspace.workspaceId}`, `overflow:${workspace.workspaceId}`,
        ...workspace.sessionIds.map(id => `session:${id}`),
      ];
      // The host still enforces its own workspace permissions. This just scopes the
      // native session sidebar in the embedded view.
      style.textContent = `[data-sidebar-list-area] [data-row-key]:not(${
        visible.map(key => `[data-row-key="${CSS.escape(key)}"]`).join(",")
      }) { display: none !important; }`;
    }

    function apply(ctx) {
      const source = new URLSearchParams(location.hash.slice(1)).get("experiment");
      if (!source || window.parent === window) return;
      const workspaces = ctx.get("workspaces");
      const sessions = ctx.get("sessions");
      const uiWorkspace = ctx.get("uiWorkspace");
      const layout = ctx.get("layout");
      const lifetime = new AbortController();
      const signal = lifetime.signal;
      const style = document.createElement("style");
      document.head.append(style);
      let unsubscribe;
      const report = (status, error) => {
        if (!signal.aborted) {
          window.parent.postMessage({type: "experiment-harness", source, status, error}, location.origin);
        }
      };
      async function open() {
        const response = await fetch(`/api/experiments/sources/${encodeURIComponent(source)}/harness`, {
          method: "POST", signal,
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || "Could not open this experiment");
        await waitForLists(workspaces.list, sessions.list, signal);
        const workspace = await workspaces.create({path: result.path});
        signal.throwIfAborted();
        function updateSidebar() {
          const current = workspaces.list.getSnapshot().items.find(item => item.workspaceId === workspace.workspaceId);
          scopeSidebar(style, current || workspace);
        }
        unsubscribe = workspaces.list.subscribe(updateSidebar);
        updateSidebar();
        const {archivedSessionIds} = workspaces.list.getSnapshot();
        const {byId} = sessions.list.getSnapshot();
        const recent = workspace.sessionIds.map(id => byId[id])
          .filter(item => item && item.cwd === workspace.path && !item.blank && !archivedSessionIds.includes(item.id))
          .sort((a, b) => b.updatedAt - a.updatedAt)[0];
        if (recent) {
          layout.beginNavigation();
          uiWorkspace.openSession(recent.id);
        } else {
          await uiWorkspace.openWorkspace(workspace.workspaceId);
        }
        report("ready");
      }
      open().catch(error => report("error", error.message));
      return () => {
        lifetime.abort();
        unsubscribe?.();
        style.remove();
      };
    }
    return {inject, apply};
  },
});
