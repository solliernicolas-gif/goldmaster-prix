# goldmaster-prix : branche release

Les versions de l'addon **GoldMaster** et de son compagnon, que les compagnons installés téléchargent
tout seuls toutes les heures.

- `latest.json` : la dernière version, ses zips et leurs empreintes SHA-256 ; `latest.json.sig` : sa
  signature. Un compagnon n'installe rien si la signature ne correspond pas à sa clé publique.
- `GoldMaster-X.Y.Z.zip` : l'addon seul (mise à jour automatique).
- `GoldMaster-Companion-*.zip` : les scripts du compagnon (mise à jour automatique).
- `GoldMaster-Installation-X.Y.Z.zip` : le paquet à décompresser dans `Interface\AddOns` pour une
  première installation (voir son LISEZMOI.txt).
