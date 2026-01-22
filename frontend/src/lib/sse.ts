 export function connectSSE(url: string, onMessage: (data: any) => void) {
   const es = new EventSource(url)
   es.onmessage = (e) => {
     try { onMessage(JSON.parse(e.data)) } catch {}
   }
   es.onerror = () => { es.close() }
   return es
 }

