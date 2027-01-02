export type Role = "delivery" | "administrator";

export type SessionUser = {
  id: string;
  username: string;
  name: string;
  role: Role;
};

export function roleLabel(role: Role): string {
  return role === "administrator" ? "Administrator" : "Delivery user";
}
