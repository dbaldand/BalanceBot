/// <reference types="vite/client" />

declare module "*.pgm?url" {
  const src: string;
  export default src;
}

declare module "*.yaml?raw" {
  const src: string;
  export default src;
}
