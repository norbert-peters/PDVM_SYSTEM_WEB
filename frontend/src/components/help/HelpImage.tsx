/** Bild der Hilfe: wird mit Token geladen und als Blob-URL angezeigt; Ersatz ist der Alternativtext. */
import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { helpAPI } from '../../api/client'
import { uiText } from '../../i18n/uiTexts'
import './help.css'

export function HelpImage({ refUid, alt }: { refUid: string; alt: string }) {
  const query = useQuery({
    queryKey: ['help-image', refUid],
    queryFn: () => helpAPI.imageBlob(refUid),
    staleTime: Infinity,
    gcTime: 10 * 60_000,
    retry: false,
  })
  const [url, setUrl] = useState<string | null>(null)

  useEffect(() => {
    if (!query.data) {
      setUrl(null)
      return
    }
    const objectUrl = URL.createObjectURL(query.data)
    setUrl(objectUrl)
    return () => URL.revokeObjectURL(objectUrl)
  }, [query.data])

  if (url) return <img className="pdvm-help__image" src={url} alt={alt} />
  return <div className="pdvm-help__imagePlaceholder">{query.isError ? alt || uiText('help.image') : uiText('help.loading')}</div>
}
