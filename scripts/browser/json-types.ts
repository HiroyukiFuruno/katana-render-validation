export type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

export type JsonInput = JsonValue | undefined | JsonInput[] | JsonObject;
export type JsonObject = { [key: string]: JsonInput };
