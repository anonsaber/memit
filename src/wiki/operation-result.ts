/**
 * Shared structured result returned by domain service operations.
 */

export interface OperationResult {
  readonly ok: boolean;
  readonly status: string;
  readonly httpStatus: number;
  readonly message: string;
  readonly data: Record<string, unknown>;
}

export function okResult(
  status: string,
  message: string,
  data: Record<string, unknown> = {},
  httpStatus = 200,
): OperationResult {
  return { ok: true, status, httpStatus, message, data };
}

export function errResult(
  status: string,
  httpStatus: number,
  message: string,
  data: Record<string, unknown> = {},
): OperationResult {
  return { ok: false, status, httpStatus, message, data };
}

export function operationResultToDict(res: OperationResult): Record<string, unknown> {
  return {
    ok: res.ok,
    status: res.status,
    message: res.message,
    ...res.data,
  };
}
