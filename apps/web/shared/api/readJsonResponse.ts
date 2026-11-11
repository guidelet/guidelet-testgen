export async function readJsonResponse<T>(response: Response, path: string): Promise<T> {
  const body = await response.text();
  if (!body.trim()) {
    throw new Error(`Máy chủ trả về dữ liệu rỗng cho ${path} (HTTP ${response.status}). Vui lòng thử lại.`);
  }
  let payload: T & { detail?: string; error?: { message?: string } };
  try {
    payload = JSON.parse(body) as typeof payload;
  } catch {
    throw new Error(`Phản hồi từ máy chủ không hợp lệ cho ${path} (HTTP ${response.status}).`);
  }
  if (!response.ok) {
    throw new Error(payload.detail || payload.error?.message || `Yêu cầu thất bại (HTTP ${response.status}).`);
  }
  return payload;
}
