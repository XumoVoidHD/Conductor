import { api, ApiError, getAuthGeneration } from "./api";

// A Docker network change can drop the response after deletion succeeds. Read
// the current state to reconcile that outcome; never replay the mutation.
export async function deleteWorker(nodeId: string): Promise<unknown> {
  const generation = getAuthGeneration();
  const checkSession = () => {
    if (getAuthGeneration() !== generation) {
      throw new ApiError("Session changed. Refresh Workers to check deletion status.", 401);
    }
  };
  const path = `/api/v1/nodes/${encodeURIComponent(nodeId)}`;
  try {
    const result = await api(path, { method: "DELETE" });
    checkSession();
    return result;
  } catch (error) {
    checkSession();
    if (!(error instanceof ApiError) || error.status !== 0) throw error;
    for (let attempt = 0; attempt < 4; attempt++) {
      await new Promise((resolve) => setTimeout(resolve, 750));
      checkSession();
      try {
        await api(path);
        checkSession();
      } catch (probeError) {
        checkSession();
        if (probeError instanceof ApiError && probeError.status === 404) {
          return { status: "ok", message: "Worker deleted." };
        }
        if (!(probeError instanceof ApiError) || probeError.status !== 0) {
          throw probeError;
        }
      }
    }
    throw new ApiError(
      "The connection was interrupted and deletion could not be confirmed. Refresh Workers to check its status.",
      0,
    );
  }
}
