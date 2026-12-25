/**
 * Immutable blob storage protocol and adapters (in-memory and Cloudflare R2).
 *
 * # [PLANS]: 5. Add original email and attachment storage, pending processing, safe retries and evidence retention.
 * # [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
 */

export interface StoredBlob {
  readonly key: string;
  readonly data: Uint8Array;
  readonly media_type: string;
}

export interface BlobStore {
  put(key: string, data: Uint8Array, mediaType: string): Promise<void>;
  get(key: string): Promise<StoredBlob | null>;
  exists(key: string): Promise<boolean>;
  delete(key: string): Promise<void>;
}

export class MemoryBlobStore implements BlobStore {
  private readonly blobs = new Map<string, StoredBlob>();

  async put(key: string, data: Uint8Array, mediaType: string): Promise<void> {
    this.blobs.set(key, {
      key,
      data: new Uint8Array(data),
      media_type: mediaType,
    });
  }

  async get(key: string): Promise<StoredBlob | null> {
    return this.blobs.get(key) ?? null;
  }

  async exists(key: string): Promise<boolean> {
    return this.blobs.has(key);
  }

  async delete(key: string): Promise<void> {
    this.blobs.delete(key);
  }
}

export class R2BlobStore implements BlobStore {
  constructor(private readonly bucket: R2Bucket) {}

  async put(key: string, data: Uint8Array, mediaType: string): Promise<void> {
    await this.bucket.put(key, data, {
      httpMetadata: { contentType: mediaType },
    });
  }

  async get(key: string): Promise<StoredBlob | null> {
    const obj = await this.bucket.get(key);
    if (obj === null) {
      return null;
    }
    const buf = await obj.arrayBuffer();
    const mediaType = obj.httpMetadata?.contentType || "application/octet-stream";
    return {
      key,
      data: new Uint8Array(buf),
      media_type: mediaType,
    };
  }

  async exists(key: string): Promise<boolean> {
    const head = await this.bucket.head(key);
    return head !== null;
  }

  async delete(key: string): Promise<void> {
    await this.bucket.delete(key);
  }
}
