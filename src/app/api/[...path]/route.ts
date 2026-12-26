import { NextRequest, NextResponse } from 'next/server';

const BACKEND_URL = process.env.BACKEND_INTERNAL_URL || 'http://127.0.0.1:8000';

// Forwards /api/* to the backend.
// - Passes the login token (Authorization) so the backend knows who is calling.
// - Sends the body as raw bytes so uploaded files (PDFs, photos) are never corrupted.
async function forward(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params;
  const targetUrl = `${BACKEND_URL}/api/${path.join('/')}${req.nextUrl.search}`;

  const headers: Record<string, string> = {};
  const contentType = req.headers.get('content-type');
  const authorization = req.headers.get('authorization');
  if (contentType) headers['content-type'] = contentType;
  if (authorization) headers['authorization'] = authorization;

  const hasBody = req.method !== 'GET' && req.method !== 'HEAD';

  try {
    const res = await fetch(targetUrl, {
      method: req.method,
      headers,
      body: hasBody ? await req.arrayBuffer() : undefined,
    });
    const responseHeaders: Record<string, string> = {
      'content-type': res.headers.get('content-type') || 'application/json',
    };
    const disposition = res.headers.get('content-disposition');
    if (disposition) responseHeaders['content-disposition'] = disposition;
    return new NextResponse(await res.arrayBuffer(), { status: res.status, headers: responseHeaders });
  } catch {
    return NextResponse.json({ error: 'The Tidy Matter server could not be reached.' }, { status: 502 });
  }
}

export { forward as GET, forward as POST, forward as PUT, forward as PATCH, forward as DELETE };
