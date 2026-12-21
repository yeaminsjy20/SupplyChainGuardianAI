declare module 'swagger-ui-react' {
  import type { ComponentType } from 'react';

  export interface SwaggerUIRequest {
    url: string;
    method: string;
    headers: Record<string, string>;
    body?: unknown;
    [key: string]: unknown;
  }

  export interface SwaggerUIProps {
    spec?: Record<string, unknown>;
    url?: string;
    docExpansion?: 'list' | 'full' | 'none';
    defaultModelsExpandDepth?: number;
    defaultModelExpandDepth?: number;
    filter?: boolean | string;
    tryItOutEnabled?: boolean;
    persistAuthorization?: boolean;
    requestInterceptor?: (req: SwaggerUIRequest) => SwaggerUIRequest | Promise<SwaggerUIRequest>;
  }

  const SwaggerUI: ComponentType<SwaggerUIProps>;
  export default SwaggerUI;
}
