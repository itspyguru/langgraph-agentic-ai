# Built by scripts/make_kaggle_bench.py from kaggle/bench_src.py: edit that file, not this one.
import base64
import os
import sys

os.environ.setdefault('VLLM_SPEC', 'vllm')
os.makedirs('/kaggle/working', exist_ok=True)
with open('/kaggle/working/gateway.py', 'wb') as handle:
    handle.write(base64.b64decode('IiIiZXAxODogYSBtb2RlbCBnYXRld2F5LiBFdmVyeSBtb2RlbCBjYWxsIGluIFlhdHJhRGVzayBjYW4gZ28gdGhyb3VnaCBvbmUgcGxhY2UgdGhhdCBkZWNpZGVzIHdoYXQgaGFwcGVucwp3aGVuIGEgcHJvdmlkZXIgaXMgc2xvdywgYnVzeSBvciBkb3duLgoKRml2ZSBwYXJ0cywgZWFjaCBvbmUgYSBmZXcgbGluZXMsIGJ1aWx0IGJ5IGhhbmQ6CiAgICB0aW1lb3V0ICAgICAgICAgIGdpdmUgdXAgb24gYSBjYWxsIHRoYXQgdGFrZXMgdG9vIGxvbmcgKGFzeW5jaW8ud2FpdF9mb3IpCiAgICByZXRyeSAgICAgICAgICAgIHRyeSBhZ2Fpbiwgd2FpdGluZyBsb25nZXIgZWFjaCB0aW1lIChleHBvbmVudGlhbCBiYWNrb2ZmKSwgd2l0aCBqaXR0ZXIKICAgIHJhdGUgbGltaXQgICAgICAgYSB0b2tlbiBidWNrZXQ6IG5ldmVyIHNlbmQgYSBwcm92aWRlciBtb3JlIHRoYW4gTiBjYWxscyBhIHNlY29uZAogICAgY2lyY3VpdCBicmVha2VyICBhZnRlciBLIGZhaWx1cmVzIGluIGEgcm93LCBzdG9wIGNhbGxpbmcgdGhhdCBwcm92aWRlciBmb3IgYSB3aGlsZQogICAgZmFsbGJhY2sgY2hhaW4gICBtb2RlbCBBIC0+IG1vZGVsIEIgLT4gYSBjYWNoZWQgYW5zd2VyIC0+IGEgcG9saXRlIHJlZnVzYWwKClByb3ZpZGVycyBhcmUgYW55dGhpbmcgd2l0aCBgYXN5bmMgY29tcGxldGUobWVzc2FnZXMpIC0+IFJlcGx5YC4gRmFrZVByb3ZpZGVyIGZhaWxzIG9uIHB1cnBvc2UsIHNvIGV2ZXJ5CnBhcnQgY2FuIGJlIHRyaXBwZWQgb24gY2FtZXJhIHdpdGhvdXQgd2FpdGluZyBmb3IgYSByZWFsIG91dGFnZS4gT3BlbkFJUHJvdmlkZXIgdGFsa3MgdG8gYW55Ck9wZW5BSS1jb21wYXRpYmxlIGVuZHBvaW50OiBPcGVuUm91dGVyIChlcDE4KSwgb3Igb3VyIG93biB2TExNIHNlcnZlciBvbiBhIEthZ2dsZSBUNCAoZXAyMCkuIiIiCmltcG9ydCBhc3luY2lvCmltcG9ydCByYW5kb20KaW1wb3J0IHRpbWUKZnJvbSBkYXRhY2xhc3NlcyBpbXBvcnQgZGF0YWNsYXNzLCBmaWVsZAoKaW1wb3J0IGh0dHB4CmZyb20gb3BlbmFpIGltcG9ydCBBUElDb25uZWN0aW9uRXJyb3IsIEFQSVN0YXR1c0Vycm9yLCBBUElUaW1lb3V0RXJyb3IsIEFzeW5jT3BlbkFJLCBSYXRlTGltaXRFcnJvcgoKUkVGVVNBTCA9ICgiU29ycnksIG91ciBib29raW5nIGFzc2lzdGFudCBjYW4ndCBhbnN3ZXIgcmlnaHQgbm93LiBOb3RoaW5nIGhhcyBiZWVuIGJvb2tlZCBvciBjaGFyZ2VkLiAiCiAgICAgICAgICAgIlBsZWFzZSB0cnkgYWdhaW4gaW4gYSBmZXcgbWludXRlcywgb3Igd3JpdGUgdG8gdHJhdmVsQHlhdHJhZGVzay5leGFtcGxlLiIpCgoKY2xhc3MgUHJvdmlkZXJFcnJvcihFeGNlcHRpb24pOgogICAgIiIiQSBwcm92aWRlciBjYWxsIGZhaWxlZC4gcmV0cnlhYmxlOiB3b3J0aCB0cnlpbmcgYWdhaW4uIHJldHJ5X2FmdGVyOiBzZWNvbmRzIHRoZSBwcm92aWRlciBhc2tlZCB1cyB0byB3YWl0LiIiIgoKICAgIGRlZiBfX2luaXRfXyhzZWxmLCBtZXNzYWdlLCByZXRyeWFibGU9VHJ1ZSwgcmV0cnlfYWZ0ZXI9Tm9uZSk6CiAgICAgICAgc3VwZXIoKS5fX2luaXRfXyhtZXNzYWdlKQogICAgICAgIHNlbGYucmV0cnlhYmxlID0gcmV0cnlhYmxlCiAgICAgICAgc2VsZi5yZXRyeV9hZnRlciA9IHJldHJ5X2FmdGVyCgoKY2xhc3MgUmF0ZUxpbWl0ZWQoUHJvdmlkZXJFcnJvcik6CiAgICAiIiI0Mjk6IHRvbyBtYW55IGNhbGxzLiBFaXRoZXIgdGhlIHByb3ZpZGVyIHNhaWQgc28sIG9yIG91ciBvd24gdG9rZW4gYnVja2V0IGRpZC4iIiIKCgpAZGF0YWNsYXNzCmNsYXNzIFJlcGx5OgogICAgdGV4dDogc3RyCiAgICB0b2tlbnNfaW46IGludCA9IDAKICAgIHRva2Vuc19vdXQ6IGludCA9IDAKICAgIGNvc3Q6IGZsb2F0ID0gMC4wCgoKQGRhdGFjbGFzcwpjbGFzcyBBbnN3ZXI6CiAgICAiIiJXaGF0IHRoZSBnYXRld2F5IGhhbmRzIGJhY2s6IHRoZSB0ZXh0LCB3aG8gc2VydmVkIGl0LCBhbmQgZXZlcnl0aGluZyB0aGF0IGhhcHBlbmVkIG9uIHRoZSB3YXkuIiIiCiAgICB0ZXh0OiBzdHIKICAgIHNvdXJjZTogc3RyCiAgICBhdHRlbXB0czogaW50ID0gMAogICAgc2Vjb25kczogZmxvYXQgPSAwLjAKICAgIGNvc3Q6IGZsb2F0ID0gMC4wCiAgICBldmVudHM6IGxpc3QgPSBmaWVsZChkZWZhdWx0X2ZhY3Rvcnk9bGlzdCkKCgojIC0tLSAxLiB0aW1lb3V0IC0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tCgphc3luYyBkZWYgd2l0aF90aW1lb3V0KG1ha2VfY2FsbCwgc2Vjb25kcyk6CiAgICAiIiJSdW4gb25lIGNhbGwsIGJ1dCBzdG9wIHdhaXRpbmcgYWZ0ZXIgYHNlY29uZHNgLiBBIHRpbWVvdXQgaXMgd29ydGggcmV0cnlpbmc6IHRoZSBuZXh0IHRyeSBtYXkgYmUgZmFzdC4iIiIKICAgIHRyeToKICAgICAgICByZXR1cm4gYXdhaXQgYXN5bmNpby53YWl0X2ZvcihtYWtlX2NhbGwoKSwgc2Vjb25kcykKICAgIGV4Y2VwdCBUaW1lb3V0RXJyb3I6CiAgICAgICAgcmFpc2UgUHJvdmlkZXJFcnJvcihmInRpbWVkIG91dCBhZnRlciB7c2Vjb25kczpnfSBzIikgZnJvbSBOb25lCgoKIyAtLS0gMi4gcmV0cnkgd2l0aCBiYWNrb2ZmICsgaml0dGVyIC0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLQoKZGVmIGJhY2tvZmZfZGVsYXkoYXR0ZW1wdCwgYmFzZT0wLjIsIGNhcD01LjAsIHJuZz1yYW5kb20pOgogICAgIiIiJ0Z1bGwgaml0dGVyJzogYSByYW5kb20gd2FpdCBiZXR3ZWVuIDAgYW5kIGJhc2UgKiAyXmF0dGVtcHQgKGF0IG1vc3QgY2FwKS4KICAgIFdpdGhvdXQgdGhlIHJhbmRvbW5lc3MsIDUwMCBjbGllbnRzIHRoYXQgZmFpbGVkIHRvZ2V0aGVyIGFsbCByZXRyeSB0b2dldGhlciwgYW5kIGZhaWwgdG9nZXRoZXIgYWdhaW4uIiIiCiAgICByZXR1cm4gcm5nLnVuaWZvcm0oMCwgbWluKGNhcCwgYmFzZSAqIDIgKiogYXR0ZW1wdCkpCgoKYXN5bmMgZGVmIHdpdGhfcmV0cnkobWFrZV9jYWxsLCBhdHRlbXB0cz0zLCBiYXNlPTAuMiwgY2FwPTUuMCwgc2xlZXA9YXN5bmNpby5zbGVlcCwgcm5nPXJhbmRvbSwgbG9nPU5vbmUpOgogICAgIiIiQ2FsbCwgYW5kIG9uIGEgcmV0cnlhYmxlIGVycm9yIHdhaXQgYW5kIGNhbGwgYWdhaW4sIHVwIHRvIGBhdHRlbXB0c2AgdGltZXMgaW4gYWxsLgogICAgQSBwcm92aWRlcidzIFJldHJ5LUFmdGVyIHdpbnMgb3ZlciBvdXIgb3duIGJhY2tvZmYuIEVycm9ycyBsaWtlIGEgYmFkIHJlcXVlc3Qgb3Igbm8gY3JlZGl0IGZhaWwgYXQgb25jZS4iIiIKICAgIGZvciBhdHRlbXB0IGluIHJhbmdlKGF0dGVtcHRzKToKICAgICAgICB0cnk6CiAgICAgICAgICAgIHJldHVybiBhd2FpdCBtYWtlX2NhbGwoKSwgYXR0ZW1wdCArIDEKICAgICAgICBleGNlcHQgUHJvdmlkZXJFcnJvciBhcyBlcnJvcjoKICAgICAgICAgICAgbGFzdF90cnkgPSBhdHRlbXB0ID09IGF0dGVtcHRzIC0gMQogICAgICAgICAgICBpZiBub3QgZXJyb3IucmV0cnlhYmxlIG9yIGxhc3RfdHJ5OgogICAgICAgICAgICAgICAgZXJyb3IuYXR0ZW1wdHMgPSBhdHRlbXB0ICsgMQogICAgICAgICAgICAgICAgcmFpc2UKICAgICAgICAgICAgZGVsYXkgPSBiYWNrb2ZmX2RlbGF5KGF0dGVtcHQsIGJhc2UsIGNhcCwgcm5nKQogICAgICAgICAgICBpZiBlcnJvci5yZXRyeV9hZnRlciBpcyBub3QgTm9uZToKICAgICAgICAgICAgICAgIGRlbGF5ID0gbWF4KGRlbGF5LCBlcnJvci5yZXRyeV9hZnRlcikKICAgICAgICAgICAgaWYgbG9nIGlzIG5vdCBOb25lOgogICAgICAgICAgICAgICAgbG9nLmFwcGVuZChmInRyeSB7YXR0ZW1wdCArIDF9OiB7ZXJyb3J9LCB3YWl0aW5nIHtkZWxheTouMmZ9IHMiKQogICAgICAgICAgICBhd2FpdCBzbGVlcChkZWxheSkKCgojIC0tLSAzLiByYXRlIGxpbWl0OiBhIHRva2VuIGJ1Y2tldCAtLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tCgpjbGFzcyBUb2tlbkJ1Y2tldDoKICAgICIiImByYXRlYCB0b2tlbnMgZHJpcCBpbnRvIGEgYnVja2V0IGV2ZXJ5IHNlY29uZCwgdXAgdG8gYGNhcGFjaXR5YC4gRWFjaCBjYWxsIHRha2VzIG9uZS4KICAgIEEgZnVsbCBidWNrZXQgYWxsb3dzIGEgc2hvcnQgYnVyc3QuIEFuIGVtcHR5IG9uZSBtYWtlcyB0aGUgY2FsbGVyIHdhaXQsIG9yIGdvIHNvbWV3aGVyZSBlbHNlLiIiIgoKICAgIGRlZiBfX2luaXRfXyhzZWxmLCByYXRlLCBjYXBhY2l0eSwgY2xvY2s9dGltZS5tb25vdG9uaWMpOgogICAgICAgIHNlbGYucmF0ZSA9IHJhdGUKICAgICAgICBzZWxmLmNhcGFjaXR5ID0gY2FwYWNpdHkKICAgICAgICBzZWxmLnRva2VucyA9IGNhcGFjaXR5CiAgICAgICAgc2VsZi5jbG9jayA9IGNsb2NrCiAgICAgICAgc2VsZi5sYXN0ID0gY2xvY2soKQoKICAgIGRlZiByZWZpbGwoc2VsZik6CiAgICAgICAgbm93ID0gc2VsZi5jbG9jaygpCiAgICAgICAgc2VsZi50b2tlbnMgPSBtaW4oc2VsZi5jYXBhY2l0eSwgc2VsZi50b2tlbnMgKyAobm93IC0gc2VsZi5sYXN0KSAqIHNlbGYucmF0ZSkKICAgICAgICBzZWxmLmxhc3QgPSBub3cKCiAgICBkZWYgdHJ5X3Rha2Uoc2VsZik6CiAgICAgICAgc2VsZi5yZWZpbGwoKQogICAgICAgIGlmIHNlbGYudG9rZW5zID49IDE6CiAgICAgICAgICAgIHNlbGYudG9rZW5zIC09IDEKICAgICAgICAgICAgcmV0dXJuIFRydWUKICAgICAgICByZXR1cm4gRmFsc2UKCiAgICBkZWYgd2FpdF9uZWVkZWQoc2VsZik6CiAgICAgICAgIiIiU2Vjb25kcyB1bnRpbCBvbmUgd2hvbGUgdG9rZW4gaXMgYmFjay4iIiIKICAgICAgICBzZWxmLnJlZmlsbCgpCiAgICAgICAgcmV0dXJuIG1heCgwLjAsICgxIC0gc2VsZi50b2tlbnMpIC8gc2VsZi5yYXRlKQoKICAgIGFzeW5jIGRlZiBhY3F1aXJlKHNlbGYsIG1heF93YWl0PTAuMCwgc2xlZXA9YXN5bmNpby5zbGVlcCk6CiAgICAgICAgIiIiVGFrZSBhIHRva2VuLCB3YWl0aW5nIHVwIHRvIG1heF93YWl0IGZvciBvbmUuIFBhc3QgdGhhdCwgcmFpc2UgUmF0ZUxpbWl0ZWQsIHNvIHRoZSBnYXRld2F5IGNhbgogICAgICAgIHNlbmQgdGhpcyBjYWxsIHRvIHRoZSBuZXh0IHByb3ZpZGVyIGluc3RlYWQgb2YgcXVldWVpbmcgaXQgZm9yZXZlci4iIiIKICAgICAgICB3aGlsZSBub3Qgc2VsZi50cnlfdGFrZSgpOgogICAgICAgICAgICB3YWl0ID0gc2VsZi53YWl0X25lZWRlZCgpCiAgICAgICAgICAgIGlmIHdhaXQgPiBtYXhfd2FpdDoKICAgICAgICAgICAgICAgIHJhaXNlIFJhdGVMaW1pdGVkKGYicmF0ZSBsaW1pdDogbmV4dCBzbG90IGluIHt3YWl0Oi4yZn0gcyIsIHJldHJ5YWJsZT1GYWxzZSwgcmV0cnlfYWZ0ZXI9d2FpdCkKICAgICAgICAgICAgYXdhaXQgc2xlZXAod2FpdCkKCgojIC0tLSA0LiBjaXJjdWl0IGJyZWFrZXIgLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0KCmNsYXNzIENpcmN1aXRCcmVha2VyOgogICAgIiIiY2xvc2VkOiBjYWxscyBnbyB0aHJvdWdoLiBBZnRlciBgdGhyZXNob2xkYCBmYWlsdXJlcyBpbiBhIHJvdyBpdCBvcGVuczogY2FsbHMgYXJlIHJlZnVzZWQgYXQgb25jZSwKICAgIHdpdGhvdXQgd2FpdGluZyBmb3IgdGhlIHByb3ZpZGVyIHRvIHRpbWUgb3V0IGFnYWluLiBBZnRlciBgcmVzZXRfYWZ0ZXJgIHNlY29uZHMgaXQgbGV0cyBvbmUgY2FsbAogICAgdGhyb3VnaCAoaGFsZi1vcGVuKS4gSWYgdGhhdCBvbmUgd29ya3MgaXQgY2xvc2VzLCBpZiBpdCBmYWlscyBpdCBvcGVucyBhZ2Fpbi4iIiIKCiAgICBkZWYgX19pbml0X18oc2VsZiwgdGhyZXNob2xkPTMsIHJlc2V0X2FmdGVyPTEwLjAsIGNsb2NrPXRpbWUubW9ub3RvbmljKToKICAgICAgICBzZWxmLnRocmVzaG9sZCA9IHRocmVzaG9sZAogICAgICAgIHNlbGYucmVzZXRfYWZ0ZXIgPSByZXNldF9hZnRlcgogICAgICAgIHNlbGYuY2xvY2sgPSBjbG9jawogICAgICAgIHNlbGYuZmFpbHVyZXMgPSAwCiAgICAgICAgc2VsZi5zdGF0ZSA9ICJjbG9zZWQiCiAgICAgICAgc2VsZi5vcGVuZWRfYXQgPSAwLjAKCiAgICBkZWYgYWxsb3coc2VsZik6CiAgICAgICAgaWYgc2VsZi5zdGF0ZSA9PSAib3BlbiIgYW5kIHNlbGYuY2xvY2soKSAtIHNlbGYub3BlbmVkX2F0ID49IHNlbGYucmVzZXRfYWZ0ZXI6CiAgICAgICAgICAgIHNlbGYuc3RhdGUgPSAiaGFsZi1vcGVuIgogICAgICAgICAgICByZXR1cm4gVHJ1ZQogICAgICAgIHJldHVybiBzZWxmLnN0YXRlICE9ICJvcGVuIgoKICAgIGRlZiByZWNvcmRfc3VjY2VzcyhzZWxmKToKICAgICAgICBzZWxmLmZhaWx1cmVzID0gMAogICAgICAgIHNlbGYuc3RhdGUgPSAiY2xvc2VkIgoKICAgIGRlZiByZWNvcmRfZmFpbHVyZShzZWxmKToKICAgICAgICBzZWxmLmZhaWx1cmVzICs9IDEKICAgICAgICBpZiBzZWxmLnN0YXRlID09ICJoYWxmLW9wZW4iIG9yIHNlbGYuZmFpbHVyZXMgPj0gc2VsZi50aHJlc2hvbGQ6CiAgICAgICAgICAgIHNlbGYuc3RhdGUgPSAib3BlbiIKICAgICAgICAgICAgc2VsZi5vcGVuZWRfYXQgPSBzZWxmLmNsb2NrKCkKCgojIC0tLSA1LiB0aGUgZ2F0ZXdheTogdGhlIGZhbGxiYWNrIGNoYWluIC0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tCgpAZGF0YWNsYXNzCmNsYXNzIFJvdXRlOgogICAgIiIiT25lIHByb3ZpZGVyIGluIHRoZSBjaGFpbiwgd2l0aCBpdHMgb3duIGxpbWl0cy4gRWFjaCBwcm92aWRlciBnZXRzIGl0cyBvd24gYnJlYWtlciBhbmQgYnVja2V0OgogICAgSGFpa3UgYmVpbmcgZG93biBzYXlzIG5vdGhpbmcgYWJvdXQgR2VtaW5pLiIiIgogICAgcHJvdmlkZXI6IG9iamVjdAogICAgdGltZW91dDogZmxvYXQgPSAyMC4wCiAgICBhdHRlbXB0czogaW50ID0gMwogICAgYnJlYWtlcjogQ2lyY3VpdEJyZWFrZXIgPSBmaWVsZChkZWZhdWx0X2ZhY3Rvcnk9Q2lyY3VpdEJyZWFrZXIpCiAgICBidWNrZXQ6IFRva2VuQnVja2V0IHwgTm9uZSA9IE5vbmUKICAgIG1heF93YWl0OiBmbG9hdCA9IDAuNQoKCmRlZiBjYWNoZV9rZXkobWVzc2FnZXMpOgogICAgIiIiVGhlIGZhbGxiYWNrIGNhY2hlIGlzIGtleWVkIG9uIHRoZSBsYXN0IHVzZXIgbWVzc2FnZSAoZXAxOSBidWlsZHMgcmVhbCBjYWNoZXMpLiIiIgogICAgZm9yIG1lc3NhZ2UgaW4gcmV2ZXJzZWQobWVzc2FnZXMpOgogICAgICAgIGlmIG1lc3NhZ2VbInJvbGUiXSA9PSAidXNlciI6CiAgICAgICAgICAgIHJldHVybiAiICIuam9pbihtZXNzYWdlWyJjb250ZW50Il0ubG93ZXIoKS5zcGxpdCgpKQogICAgcmV0dXJuICIiCgoKY2xhc3MgR2F0ZXdheToKICAgIGRlZiBfX2luaXRfXyhzZWxmLCByb3V0ZXMsIGNhY2hlPU5vbmUsIHNsZWVwPWFzeW5jaW8uc2xlZXAsIHJuZz1Ob25lLCBiYXNlPTAuMik6CiAgICAgICAgc2VsZi5yb3V0ZXMgPSByb3V0ZXMKICAgICAgICBzZWxmLmNhY2hlID0ge30gaWYgY2FjaGUgaXMgTm9uZSBlbHNlIGNhY2hlICAgIyBsYXN0IGdvb2QgYW5zd2VyIHBlciBxdWVzdGlvbjogdGhlIHRoaXJkIGZhbGxiYWNrCiAgICAgICAgc2VsZi5zbGVlcCA9IHNsZWVwCiAgICAgICAgc2VsZi5ybmcgPSBybmcgb3IgcmFuZG9tLlJhbmRvbSgpCiAgICAgICAgc2VsZi5iYXNlID0gYmFzZQoKICAgIGFzeW5jIGRlZiBjb21wbGV0ZShzZWxmLCBtZXNzYWdlcyk6CiAgICAgICAgc3RhcnQgPSB0aW1lLnBlcmZfY291bnRlcigpCiAgICAgICAgZXZlbnRzID0gW10KICAgICAgICBhdHRlbXB0cyA9IDAKICAgICAgICBmb3Igcm91dGUgaW4gc2VsZi5yb3V0ZXM6CiAgICAgICAgICAgIG5hbWUgPSByb3V0ZS5wcm92aWRlci5uYW1lCiAgICAgICAgICAgIGlmIG5vdCByb3V0ZS5icmVha2VyLmFsbG93KCk6CiAgICAgICAgICAgICAgICBldmVudHMuYXBwZW5kKGYie25hbWV9OiBjaXJjdWl0IG9wZW4sIHNraXBwZWQiKQogICAgICAgICAgICAgICAgY29udGludWUKICAgICAgICAgICAgaWYgcm91dGUuYnVja2V0IGlzIG5vdCBOb25lOgogICAgICAgICAgICAgICAgdHJ5OgogICAgICAgICAgICAgICAgICAgIGF3YWl0IHJvdXRlLmJ1Y2tldC5hY3F1aXJlKHJvdXRlLm1heF93YWl0LCBzbGVlcD1zZWxmLnNsZWVwKQogICAgICAgICAgICAgICAgZXhjZXB0IFJhdGVMaW1pdGVkIGFzIGVycm9yOgogICAgICAgICAgICAgICAgICAgIGV2ZW50cy5hcHBlbmQoZiJ7bmFtZX06IHtlcnJvcn0sIG5leHQgcHJvdmlkZXIiKQogICAgICAgICAgICAgICAgICAgIGNvbnRpbnVlCiAgICAgICAgICAgIGxvZyA9IFtdCiAgICAgICAgICAgIHRyeToKICAgICAgICAgICAgICAgIHJlcGx5LCB0cmllcyA9IGF3YWl0IHdpdGhfcmV0cnkoCiAgICAgICAgICAgICAgICAgICAgbGFtYmRhOiB3aXRoX3RpbWVvdXQobGFtYmRhOiByb3V0ZS5wcm92aWRlci5jb21wbGV0ZShtZXNzYWdlcyksIHJvdXRlLnRpbWVvdXQpLAogICAgICAgICAgICAgICAgICAgIGF0dGVtcHRzPXJvdXRlLmF0dGVtcHRzLCBiYXNlPXNlbGYuYmFzZSwgc2xlZXA9c2VsZi5zbGVlcCwgcm5nPXNlbGYucm5nLCBsb2c9bG9nKQogICAgICAgICAgICBleGNlcHQgUHJvdmlkZXJFcnJvciBhcyBlcnJvcjoKICAgICAgICAgICAgICAgIGF0dGVtcHRzICs9IGdldGF0dHIoZXJyb3IsICJhdHRlbXB0cyIsIDEpCiAgICAgICAgICAgICAgICByb3V0ZS5icmVha2VyLnJlY29yZF9mYWlsdXJlKCkKICAgICAgICAgICAgICAgIGV2ZW50cy5leHRlbmQoZiJ7bmFtZX06IHtsaW5lfSIgZm9yIGxpbmUgaW4gbG9nKQogICAgICAgICAgICAgICAgZXZlbnRzLmFwcGVuZChmIntuYW1lfTogZmFpbGVkICh7ZXJyb3J9KSwgYnJlYWtlciB7cm91dGUuYnJlYWtlci5zdGF0ZX0iKQogICAgICAgICAgICAgICAgY29udGludWUKICAgICAgICAgICAgYXR0ZW1wdHMgKz0gdHJpZXMKICAgICAgICAgICAgcm91dGUuYnJlYWtlci5yZWNvcmRfc3VjY2VzcygpCiAgICAgICAgICAgIGV2ZW50cy5leHRlbmQoZiJ7bmFtZX06IHtsaW5lfSIgZm9yIGxpbmUgaW4gbG9nKQogICAgICAgICAgICBzZWxmLmNhY2hlW2NhY2hlX2tleShtZXNzYWdlcyldID0gcmVwbHkudGV4dAogICAgICAgICAgICByZXR1cm4gQW5zd2VyKHJlcGx5LnRleHQsIG5hbWUsIGF0dGVtcHRzLCB0aW1lLnBlcmZfY291bnRlcigpIC0gc3RhcnQsIHJlcGx5LmNvc3QsIGV2ZW50cykKICAgICAgICBjYWNoZWQgPSBzZWxmLmNhY2hlLmdldChjYWNoZV9rZXkobWVzc2FnZXMpKQogICAgICAgIGlmIGNhY2hlZCBpcyBub3QgTm9uZToKICAgICAgICAgICAgZXZlbnRzLmFwcGVuZCgiZXZlcnkgcHJvdmlkZXIgZmFpbGVkOiBhIGNhY2hlZCBhbnN3ZXIiKQogICAgICAgICAgICByZXR1cm4gQW5zd2VyKGNhY2hlZCwgImNhY2hlIiwgYXR0ZW1wdHMsIHRpbWUucGVyZl9jb3VudGVyKCkgLSBzdGFydCwgMC4wLCBldmVudHMpCiAgICAgICAgZXZlbnRzLmFwcGVuZCgiZXZlcnkgcHJvdmlkZXIgZmFpbGVkLCBub3RoaW5nIGNhY2hlZDogYSBwb2xpdGUgcmVmdXNhbCIpCiAgICAgICAgcmV0dXJuIEFuc3dlcihSRUZVU0FMLCAicmVmdXNhbCIsIGF0dGVtcHRzLCB0aW1lLnBlcmZfY291bnRlcigpIC0gc3RhcnQsIDAuMCwgZXZlbnRzKQoKCiMgLS0tIHByb3ZpZGVycyAtLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLQoKY2xhc3MgRmFrZVByb3ZpZGVyOgogICAgIiIiQSBwcm92aWRlciB0aGF0IGRvZXMgd2hhdCBpdHMgcGxhbiBzYXlzLCBvbmUgZW50cnkgcGVyIGNhbGwsIHRoZW4gYHRoZW5gIGZvciBldmVyeSBjYWxsIGFmdGVyOgogICAgICAgICJvayIgICAgIGFuc3dlciBhZnRlciBgbGF0ZW5jeWAgc2Vjb25kcwogICAgICAgICJlcnJvciIgIGEgNTAwLCByZXRyeWFibGUKICAgICAgICAiaGFuZyIgICBuZXZlciBhbnN3ZXIgKG9ubHkgYSB0aW1lb3V0IGdldHMgdXMgb3V0KQogICAgICAgICI0MjkiICAgIHRvbyBtYW55IHJlcXVlc3RzLCB3aXRoIFJldHJ5LUFmdGVyOiByZXRyeV9hZnRlcgogICAgICAgICJiYWQiICAgIGEgNDAwLCBub3Qgd29ydGggcmV0cnlpbmciIiIKCiAgICBkZWYgX19pbml0X18oc2VsZiwgbmFtZSwgcGxhbj0oKSwgdGhlbj0ib2siLCBsYXRlbmN5PTAuMDUsIHJldHJ5X2FmdGVyPTAuNSwgdGV4dD1Ob25lKToKICAgICAgICBzZWxmLm5hbWUgPSBuYW1lCiAgICAgICAgc2VsZi5wbGFuID0gbGlzdChwbGFuKQogICAgICAgIHNlbGYudGhlbiA9IHRoZW4KICAgICAgICBzZWxmLmxhdGVuY3kgPSBsYXRlbmN5CiAgICAgICAgc2VsZi5yZXRyeV9hZnRlciA9IHJldHJ5X2FmdGVyCiAgICAgICAgc2VsZi50ZXh0ID0gdGV4dCBvciBmImFuc3dlciBmcm9tIHtuYW1lfSIKICAgICAgICBzZWxmLmNhbGxzID0gMAoKICAgIGFzeW5jIGRlZiBjb21wbGV0ZShzZWxmLCBtZXNzYWdlcyk6CiAgICAgICAgc2VsZi5jYWxscyArPSAxCiAgICAgICAgb3V0Y29tZSA9IHNlbGYucGxhbi5wb3AoMCkgaWYgc2VsZi5wbGFuIGVsc2Ugc2VsZi50aGVuCiAgICAgICAgaWYgb3V0Y29tZSA9PSAiaGFuZyI6CiAgICAgICAgICAgIGF3YWl0IGFzeW5jaW8uc2xlZXAoMzYwMCkKICAgICAgICBhd2FpdCBhc3luY2lvLnNsZWVwKHNlbGYubGF0ZW5jeSkKICAgICAgICBpZiBvdXRjb21lID09ICJlcnJvciI6CiAgICAgICAgICAgIHJhaXNlIFByb3ZpZGVyRXJyb3IoZiJ7c2VsZi5uYW1lfSA1MDAgaW50ZXJuYWwgZXJyb3IiKQogICAgICAgIGlmIG91dGNvbWUgPT0gIjQyOSI6CiAgICAgICAgICAgIHJhaXNlIFJhdGVMaW1pdGVkKGYie3NlbGYubmFtZX0gNDI5IHRvbyBtYW55IHJlcXVlc3RzIiwgcmV0cnlfYWZ0ZXI9c2VsZi5yZXRyeV9hZnRlcikKICAgICAgICBpZiBvdXRjb21lID09ICJiYWQiOgogICAgICAgICAgICByYWlzZSBQcm92aWRlckVycm9yKGYie3NlbGYubmFtZX0gNDAwIGJhZCByZXF1ZXN0IiwgcmV0cnlhYmxlPUZhbHNlKQogICAgICAgIHJldHVybiBSZXBseShzZWxmLnRleHQsIHRva2Vuc19pbj0xMDAsIHRva2Vuc19vdXQ9MjApCgoKY2xhc3MgRmF1bHR5OgogICAgIiIiV3JhcHMgYSByZWFsIHByb3ZpZGVyIGFuZCBpbmplY3RzIGZhdWx0cyBmcm9tIGEgcGxhbiBmaXJzdDogYSByZWFsIG1vZGVsIGJlaGluZCBhIGZha2Ugb3V0YWdlLiIiIgoKICAgIGRlZiBfX2luaXRfXyhzZWxmLCBpbm5lciwgcGxhbj0oKSwgdGhlbj0ib2siKToKICAgICAgICBzZWxmLmlubmVyID0gaW5uZXIKICAgICAgICBzZWxmLm5hbWUgPSBpbm5lci5uYW1lCiAgICAgICAgc2VsZi5wbGFuID0gbGlzdChwbGFuKQogICAgICAgIHNlbGYudGhlbiA9IHRoZW4KCiAgICBhc3luYyBkZWYgY29tcGxldGUoc2VsZiwgbWVzc2FnZXMpOgogICAgICAgIG91dGNvbWUgPSBzZWxmLnBsYW4ucG9wKDApIGlmIHNlbGYucGxhbiBlbHNlIHNlbGYudGhlbgogICAgICAgIGlmIG91dGNvbWUgPT0gIm9rIjoKICAgICAgICAgICAgcmV0dXJuIGF3YWl0IHNlbGYuaW5uZXIuY29tcGxldGUobWVzc2FnZXMpCiAgICAgICAgcmV0dXJuIGF3YWl0IEZha2VQcm92aWRlcihzZWxmLm5hbWUsIFtvdXRjb21lXSwgbGF0ZW5jeT0wKS5jb21wbGV0ZShtZXNzYWdlcykKCgpjbGFzcyBPcGVuQUlQcm92aWRlcjoKICAgICIiIkFueSBPcGVuQUktY29tcGF0aWJsZSBjaGF0IGVuZHBvaW50LiBtYXhfcmV0cmllcz0wIG9uIHB1cnBvc2U6IHRoZSBPcGVuQUkgU0RLIHJldHJpZXMgdHdpY2UgYnkKICAgIGl0c2VsZiwgYW5kIGl0cyBoaWRkZW4gcmV0cmllcyBzdGFja2VkIHVuZGVyIG91cnMgbWFkZSBvbmUgZmFpbGluZyBjYWxsIGludG8gbmluZSAoZXAxOCkuIiIiCgogICAgZGVmIF9faW5pdF9fKHNlbGYsIG5hbWUsIG1vZGVsLCBiYXNlX3VybCwgYXBpX2tleSwgcHJpY2VfaW49MC4wLCBwcmljZV9vdXQ9MC4wLCBtYXhfdG9rZW5zPTQwMCwgZXh0cmFfYm9keT1Ob25lKToKICAgICAgICBzZWxmLm5hbWUgPSBuYW1lCiAgICAgICAgc2VsZi5tb2RlbCA9IG1vZGVsCiAgICAgICAgc2VsZi5wcmljZV9pbiA9IHByaWNlX2luCiAgICAgICAgc2VsZi5wcmljZV9vdXQgPSBwcmljZV9vdXQKICAgICAgICBzZWxmLm1heF90b2tlbnMgPSBtYXhfdG9rZW5zCiAgICAgICAgc2VsZi5leHRyYV9ib2R5ID0gZXh0cmFfYm9keQogICAgICAgIHNlbGYuY2xpZW50ID0gQXN5bmNPcGVuQUkoYmFzZV91cmw9YmFzZV91cmwsIGFwaV9rZXk9YXBpX2tleSwgbWF4X3JldHJpZXM9MCkKCiAgICBhc3luYyBkZWYgY29tcGxldGUoc2VsZiwgbWVzc2FnZXMpOgogICAgICAgIHRyeToKICAgICAgICAgICAgcmVzcG9uc2UgPSBhd2FpdCBzZWxmLmNsaWVudC5jaGF0LmNvbXBsZXRpb25zLmNyZWF0ZSgKICAgICAgICAgICAgICAgIG1vZGVsPXNlbGYubW9kZWwsIG1lc3NhZ2VzPW1lc3NhZ2VzLCBtYXhfdG9rZW5zPXNlbGYubWF4X3Rva2VucywgZXh0cmFfYm9keT1zZWxmLmV4dHJhX2JvZHkpCiAgICAgICAgZXhjZXB0IFJhdGVMaW1pdEVycm9yIGFzIGVycm9yOgogICAgICAgICAgICByZXRyeV9hZnRlciA9IGVycm9yLnJlc3BvbnNlLmhlYWRlcnMuZ2V0KCJyZXRyeS1hZnRlciIpCiAgICAgICAgICAgIHJhaXNlIFJhdGVMaW1pdGVkKGYie3NlbGYubmFtZX0gNDI5IiwgcmV0cnlfYWZ0ZXI9ZmxvYXQocmV0cnlfYWZ0ZXIpIGlmIHJldHJ5X2FmdGVyIGVsc2UgTm9uZSkgZnJvbSBOb25lCiAgICAgICAgZXhjZXB0IEFQSVRpbWVvdXRFcnJvcjoKICAgICAgICAgICAgcmFpc2UgUHJvdmlkZXJFcnJvcihmIntzZWxmLm5hbWV9IGNsaWVudCB0aW1lb3V0IikgZnJvbSBOb25lCiAgICAgICAgZXhjZXB0IEFQSUNvbm5lY3Rpb25FcnJvciBhcyBlcnJvcjoKICAgICAgICAgICAgcmFpc2UgUHJvdmlkZXJFcnJvcihmIntzZWxmLm5hbWV9IGNvbm5lY3Rpb24gZXJyb3I6IHtlcnJvcn0iKSBmcm9tIE5vbmUKICAgICAgICBleGNlcHQgQVBJU3RhdHVzRXJyb3IgYXMgZXJyb3I6CiAgICAgICAgICAgIHJldHJ5YWJsZSA9IGVycm9yLnN0YXR1c19jb2RlID49IDUwMCBvciBlcnJvci5zdGF0dXNfY29kZSA9PSA0MDgKICAgICAgICAgICAgcmFpc2UgUHJvdmlkZXJFcnJvcihmIntzZWxmLm5hbWV9IHtlcnJvci5zdGF0dXNfY29kZX0iLCByZXRyeWFibGU9cmV0cnlhYmxlKSBmcm9tIE5vbmUKICAgICAgICBleGNlcHQgaHR0cHguSFRUUEVycm9yIGFzIGVycm9yOgogICAgICAgICAgICByYWlzZSBQcm92aWRlckVycm9yKGYie3NlbGYubmFtZX0ge3R5cGUoZXJyb3IpLl9fbmFtZV9ffSIpIGZyb20gTm9uZQogICAgICAgIHVzYWdlID0gcmVzcG9uc2UudXNhZ2UKICAgICAgICBjb3N0ID0gdXNhZ2UucHJvbXB0X3Rva2VucyAqIHNlbGYucHJpY2VfaW4gKyB1c2FnZS5jb21wbGV0aW9uX3Rva2VucyAqIHNlbGYucHJpY2Vfb3V0CiAgICAgICAgcmV0dXJuIFJlcGx5KHJlc3BvbnNlLmNob2ljZXNbMF0ubWVzc2FnZS5jb250ZW50IG9yICIiLCB1c2FnZS5wcm9tcHRfdG9rZW5zLCB1c2FnZS5jb21wbGV0aW9uX3Rva2VucywgY29zdCkKCgpkZWYgb3BlbnJvdXRlcihuYW1lLCBtb2RlbCwgcHJpY2VfaW4sIHByaWNlX291dCwgKiprd2FyZ3MpOgogICAgaW1wb3J0IGxsbQogICAgcmV0dXJuIE9wZW5BSVByb3ZpZGVyKG5hbWUsIG1vZGVsLCBsbG0uQkFTRV9VUkwsIGxsbS5BUElfS0VZLCBwcmljZV9pbiwgcHJpY2Vfb3V0LCAqKmt3YXJncykKCgpkZWYgZGVmYXVsdF9yb3V0ZXMoKToKICAgICIiIk1vZGVsIEEgaXMgSGFpa3UgNS41LCBtb2RlbCBCIGlzIEdlbWluaSAyLjUgRmxhc2ggTGl0ZSwgYSBkaWZmZXJlbnQgY29tcGFueSdzIG1vZGVsOiBhbiBvdXRhZ2UgYXQgb25lCiAgICBwcm92aWRlciByYXJlbHkgaGl0cyB0aGUgb3RoZXIuIEJvdGggdGhyb3VnaCBPcGVuUm91dGVyIGhlcmUuIFByaWNlcyBwZXIgdG9rZW4sIHJlYWQgMjYgRGVjIDIwMjYuIiIiCiAgICBub190aGlua2luZyA9IHsicmVhc29uaW5nIjogeyJlbmFibGVkIjogRmFsc2V9fQogICAgaGFpa3UgPSBvcGVucm91dGVyKCJoYWlrdS01LjUiLCAiYW50aHJvcGljL2NsYXVkZS1oYWlrdS01LjUiLCAwLjEwZS02LCAwLjUwZS02LCBleHRyYV9ib2R5PW5vX3RoaW5raW5nKQogICAgZ2VtaW5pID0gb3BlbnJvdXRlcigiZ2VtaW5pLWZsYXNoLWxpdGUiLCAiZ29vZ2xlL2dlbWluaS0yLjUtZmxhc2gtbGl0ZSIsIDAuMTBlLTYsIDAuNDBlLTYpCiAgICByZXR1cm4gW1JvdXRlKGhhaWt1LCB0aW1lb3V0PTIwKSwgUm91dGUoZ2VtaW5pLCB0aW1lb3V0PTIwKV0K'))
sys.path.insert(0, '/kaggle/working')
with open('/kaggle/working/prefix.txt', 'w') as handle:
    handle.write('You are YatraDesk\'s travel-policy assistant. Answer from this policy only, in one or two sentences.\n\n---\ntitle: Company travel policy\ntopic: company\nvalid_from: 2026-04-01\n---\n# Company travel policy\n\n## Who this applies to\nThis policy covers every work trip booked through YatraDesk by employees of the company, on any grade: staff,\nmanager and director. Contractors follow it too when the company pays for their travel. Personal trips booked on\nthe same ticket as a work trip are not allowed. Rules are numbered P-01 to P-05 so the desk and the booking agent\ncan cite them.\n\n## P-01 Fare cap per grade\nThe one-way fare cap is ₹7,000 for staff and ₹12,000 for managers. Directors have no cap. The cap is for the\nbase fare plus taxes of one flight, one way, in the cabin the traveller is allowed. A return trip has two caps,\none for each direction. If no flight fits under the cap on the day, the traveller may ask for an exception with\nform TA-7 (see "Approvals and exceptions").\n\n## P-02 Cabin class\nEveryone flies economy, either a saver or a flexi fare. Business class is allowed only for directors, or for any\nflight longer than four hours of scheduled flying time, whatever the grade. Premium economy, where an airline sells\nit, counts as economy for the cap and needs no approval.\n\n## P-03 Book ahead\nBook at least seven days before departure. A booking made fewer than seven days before the flight needs a manager\'s\napproval before the seat is paid for. Same-day emergency trips follow the emergency route in "Approvals and\nexceptions".\n\n## P-04 Refundable fares\nA non-refundable fare that costs more than ₹6,000 is not allowed. Pick the airline\'s flexi fare instead, even if it\ncosts a little more, because a non-refundable ticket that is not used is money lost. Non-refundable fares up to\n₹6,000 are fine.\n\n## P-05 Meals, seats and lounges\nSeat selection and meals bought from the airline can be expensed up to ₹600 per flight. Lounge access cannot be\nexpensed. Lounge access that a traveller gets through their own airline loyalty tier or credit card is fine, because\nit costs the company nothing.\n\n\n---\ntitle: Approvals and exceptions\ntopic: company\nvalid_from: 2026-04-01\n---\n# Approvals and exceptions\n\n## Who approves what\nA manager approves bookings made fewer than seven days ahead (P-03) and fares up to 20% above the traveller\'s cap.\nA director approves every international trip, any business-class ticket that P-02 does not already allow, and any\nfare more than 20% above the cap. The travel desk head approves group bookings of ten or more people.\n\n## Form TA-7, travel exception request\nAsk for an exception with form TA-7 in the Kharcha portal. Fill in the trip, the cheapest fare that fits the\npolicy, the fare you want, and the business reason. YatraDesk holds the seat while the approval is pending, so the\nprice does not move. Attach the TA-7 approval number to the expense claim later.\n\n## How long approval takes\nApprovers have four working hours to answer a TA-7. If they do not, the request goes to the travel desk head\nautomatically. A hold on a seat lasts only 20 minutes, so for anything that needs approval YatraDesk asks the\nairline for a longer hold or rebooks at the same price when it can.\n\n## Emergency travel\nFor same-day travel in an emergency, such as a site outage or a family member of a colleague in hospital on a\nwork trip, call the 24x7 travel desk on +91 80 4000 7777. The desk books first, and the approval can follow\nwithin two working days.\n\n\n---\ntitle: Travel expense claims\ntopic: company\nvalid_from: 2026-04-01\n---\n# Travel expense claims\n\n## Filing a claim\nFile travel expenses in the Kharcha portal within 30 days of coming back. Claims older than 60 days are not paid.\nFlights, hotels and train tickets booked through YatraDesk are paid by the company directly and do not need a claim.\n\n## Per diem\nThe daily allowance covers meals and small costs, with no receipts needed. Domestic: ₹2,000 a day for staff,\n₹3,000 for managers, actual costs for directors. International: USD 60 a day for staff and USD 90 for managers and\ndirectors. A day of travel that starts after 6 pm counts as half a day.\n\n## Receipts\nKeep a receipt for anything over ₹500. Hotel bills must be GST invoices in the company\'s name, with the company\nGSTIN 29AABCY1234F1Z5. Alcohol, minibar and personal entertainment are never paid.\n\n## Airport transfers and local travel\nAirport cabs are paid up to ₹1,500 a ride in Mumbai, Delhi NCR and Bengaluru, and up to ₹1,000 elsewhere. Use an\napp cab in the economy category. Tips up to 10% of the fare are fine.\n\n## Excess baggage\nExcess or extra baggage is paid only when it carries work equipment, such as a demo kit or tools, and a manager has\napproved it in writing before the trip. Personal extra bags are the traveller\'s cost.\n')

"""ep20 benchmark, run inside a free Kaggle T4 notebook (the client runs next to the server: a Kaggle kernel
can't take requests from outside without a tunnel, and we don't open one).

We serve Qwen2.5-1.5B-Instruct (Apache 2.0) with vLLM's OpenAI-compatible server in fp16 (the T4 has no bf16)
and measure:
    1. KV-cache use per concurrent user, TTFT and tokens/s at 1, 4, 16 and 64 users
    2. prefix caching on vs off, with a shared ~1,500-token policy prefix
    3. speculative decoding: n-gram (prompt lookup) and a draft model (Qwen2.5-0.5B), single user
    4. ep18's gateway with our server as model A, then the server killed: the breaker opens, model B answers
Results go to /kaggle/working/results.json. scripts/make_kaggle_bench.py builds bench.py from this file,
gateway.py and three policy documents."""
import asyncio
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

WORK = "/kaggle/working"
MODEL = "Qwen/Qwen2.5-1.5B-Instruct"     # Apache 2.0
DRAFT = "Qwen/Qwen2.5-0.5B-Instruct"     # Apache 2.0, same tokenizer
PORT = 8000
RESULTS = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "runs": []}
VLLM_SPEC = os.environ.get("VLLM_SPEC", "vllm")
BACKEND = None                           # set if the spike found the default attention backend fails on a T4

QUESTIONS = [
    "What is the fare cap for a manager?",
    "Can a staff member fly business class on a 5-hour flight?",
    "How many days ahead must I book?",
    "Who approves a booking made 3 days before the flight?",
    "Can I expense lounge access?",
    "What is the hotel cap in Mumbai?",
    "Is a non-refundable fare over 6,000 rupees allowed?",
    "What does form TA-7 do?",
]


def save():
    with open(f"{WORK}/results.json", "w") as handle:
        json.dump(RESULTS, handle, indent=1)


def sh(command, timeout=1800):
    done = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=timeout)
    return done.returncode, done.stdout + done.stderr


def http_get(path, timeout=5):
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=timeout) as response:
        return response.read().decode()


def start_server(label, extra=()):
    log_path = f"{WORK}/server-{label}.log"
    command = [sys.executable, "-m", "vllm.entrypoints.openai.api_server", "--model", MODEL, "--dtype", "half",
               "--max-model-len", "4096", "--gpu-memory-utilization", "0.85", "--port", str(PORT),
               "--served-model-name", "qwen-1.5b", *extra]
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="0")
    if BACKEND:
        env["VLLM_ATTENTION_BACKEND"] = BACKEND
    log = open(log_path, "w")
    server = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, env=env)
    start = time.time()
    while time.time() - start < 900:
        if server.poll() is not None:
            break
        try:
            http_get("/health", 2)
            info = {"label": label, "args": list(extra), "startup_s": round(time.time() - start, 1)}
            info.update(read_log(log_path))
            return server, info
        except OSError:
            time.sleep(2)
    server.kill()
    with open(log_path) as handle:
        tail = handle.read()[-4000:]
    return None, {"label": label + " (failed)", "args": list(extra), "backend": BACKEND, "error": tail}


def read_log(path):
    with open(path) as handle:
        text = handle.read()
    found = {}
    match = re.search(r"GPU KV cache size: ([\d,]+) tokens", text)
    if match:
        found["kv_cache_tokens"] = int(match.group(1).replace(",", ""))
    match = re.search(r"Maximum concurrency for ([\d,]+) tokens per request: ([\d.]+)x", text)
    if match:
        found["max_concurrency"] = {"tokens_per_request": match.group(1), "x": float(match.group(2))}
    match = re.search(r"Available KV cache memory: ([\d.]+) GiB", text)
    if match:
        found["kv_cache_gib"] = float(match.group(1))
    backends = sorted(set(re.findall(r"Using (\w+) (?:attention )?backend", text)))
    found["backends"] = backends
    match = re.search(r"Model loading took ([\d.]+) GiB", text)
    if match:
        found["weights_gib"] = float(match.group(1))
    return found


def stop_server(server):
    if server is None:
        return
    server.terminate()
    try:
        server.wait(60)
    except subprocess.TimeoutExpired:
        server.kill()
    time.sleep(5)


def metric(text, name):
    total = 0.0
    seen = False
    for line in text.splitlines():
        if line.startswith(name + "{") or line.startswith(name + " "):
            total += float(line.rsplit(" ", 1)[1])
            seen = True
    return total if seen else None


def metrics():
    text = http_get("/metrics")
    names = {"kv": ["vllm:kv_cache_usage_perc", "vllm:gpu_cache_usage_perc"],
             "prefix_hits": ["vllm:prefix_cache_hits_total", "vllm:gpu_prefix_cache_hits_total"],
             "prefix_queries": ["vllm:prefix_cache_queries_total", "vllm:gpu_prefix_cache_queries_total"],
             "spec_accepted": ["vllm:spec_decode_num_accepted_tokens_total"],
             "spec_drafts": ["vllm:spec_decode_num_draft_tokens_total"]}
    found = {}
    for key, options in names.items():
        for name in options:
            value = metric(text, name)
            if value is not None:
                found[key] = value
                break
    return found


async def one_request(client, messages, max_tokens):
    start = time.perf_counter()
    first = None
    tokens = 0
    stream = await client.chat.completions.create(model="qwen-1.5b", messages=messages, max_tokens=max_tokens,
                                                  temperature=0, stream=True,
                                                  stream_options={"include_usage": True})
    async for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content and first is None:
            first = time.perf_counter() - start
        if chunk.usage:
            tokens = chunk.usage.completion_tokens
    total = time.perf_counter() - start
    return {"ttft": first, "seconds": total, "tokens": tokens}


async def load(users, requests, prefix, max_tokens=128, unique_prefix=False):
    """`users` requests in flight at once, `requests` in all. Every request shares the same long system
    prompt (the policy) unless unique_prefix, then each gets its own (a cache can't help)."""
    from openai import AsyncOpenAI
    async with AsyncOpenAI(base_url=f"http://127.0.0.1:{PORT}/v1", api_key="none", max_retries=0,
                           timeout=300) as client:
        return await run_load(client, users, requests, prefix, max_tokens, unique_prefix)


async def run_load(client, users, requests, prefix, max_tokens, unique_prefix):
    before = metrics()
    peak = {"kv": 0.0}
    done = []
    queue = list(range(requests))

    async def user():
        while queue:
            number = queue.pop()
            system = prefix if not unique_prefix else f"Request {number} of {time.time()}.\n" + prefix
            messages = [{"role": "system", "content": system},
                        {"role": "user", "content": QUESTIONS[number % len(QUESTIONS)]}]
            done.append(await one_request(client, messages, max_tokens))

    async def watch():
        while True:
            try:
                peak["kv"] = max(peak["kv"], metrics().get("kv", 0.0))
            except OSError:
                pass
            await asyncio.sleep(0.1)

    watcher = asyncio.create_task(watch())
    start = time.perf_counter()
    await asyncio.gather(*(user() for _ in range(users)))
    wall = time.perf_counter() - start
    watcher.cancel()
    after = metrics()
    ttfts = sorted(row["ttft"] for row in done if row["ttft"] is not None)
    out_tokens = sum(row["tokens"] for row in done)
    per_user = [row["tokens"] / row["seconds"] for row in done if row["seconds"] > 0]
    result = {"users": users, "requests": requests, "wall_s": round(wall, 2),
              "ttft_p50": ttfts[len(ttfts) // 2], "ttft_p95": ttfts[min(len(ttfts) - 1, int(0.95 * len(ttfts)))],
              "tokens_per_s_total": round(out_tokens / wall, 1),
              "tokens_per_s_per_user": round(sum(per_user) / len(per_user), 1),
              "kv_peak_perc": round(peak["kv"] * 100, 2)}
    for key in ["prefix_hits", "prefix_queries", "spec_accepted", "spec_drafts"]:
        if key in after:
            result[key] = after[key] - before.get(key, 0.0)
    return result


COPY_TASK = ("Rewrite the 'P-01 Fare cap per grade' section of the policy above word for word, changing only the "
             "staff cap from ₹7,000 to ₹7,500.")
FREE_TASK = "Write a short, friendly email to a traveller saying their Delhi to Mumbai flight is booked."


async def single(prefix, task, max_tokens=200, repeat=3):
    from openai import AsyncOpenAI
    before = metrics()
    rows = []
    async with AsyncOpenAI(base_url=f"http://127.0.0.1:{PORT}/v1", api_key="none", max_retries=0,
                           timeout=300) as client:
        for _ in range(repeat):
            messages = [{"role": "system", "content": prefix}, {"role": "user", "content": task}]
            rows.append(await one_request(client, messages, max_tokens))
    after = metrics()
    best = rows[1:] or rows
    result = {"tokens": best[0]["tokens"],
              "tokens_per_s": round(sum(row["tokens"] / row["seconds"] for row in best) / len(best), 1),
              "ttft": round(sum(row["ttft"] for row in best) / len(best), 3)}
    if "spec_accepted" in after and "spec_drafts" in after:
        drafts = after["spec_drafts"] - before.get("spec_drafts", 0.0)
        accepted = after["spec_accepted"] - before.get("spec_accepted", 0.0)
        result["acceptance"] = round(accepted / drafts, 3) if drafts else None
    return result


async def gateway_demo(server):
    """ep18's gateway, model A = our own server. Five calls, then we kill the server and send five more."""
    import gateway
    own = gateway.OpenAIProvider("qwen-on-t4", "qwen-1.5b", f"http://127.0.0.1:{PORT}/v1", "none")
    stand_in = gateway.FakeProvider("model-B (stand-in for Haiku)", latency=0.3)
    chain = gateway.Gateway([gateway.Route(own, timeout=10, attempts=2, breaker=gateway.CircuitBreaker(3, 60)),
                             gateway.Route(stand_in, timeout=10)])
    rows = []
    for number in range(10):
        if number == 5:
            server.kill()
            server.wait()
        answer = await chain.complete([{"role": "user", "content": QUESTIONS[number % len(QUESTIONS)]}])
        rows.append({"call": number + 1, "served_by": answer.source, "attempts": answer.attempts,
                     "seconds": round(answer.seconds, 3), "events": answer.events, "text": answer.text[:120]})
    return rows


def main():
    global BACKEND
    code, out = sh("nvidia-smi --query-gpu=name,memory.total,compute_cap --format=csv,noheader")
    RESULTS["gpu"] = out.strip()
    code, out = sh(f"{sys.executable} -m pip install -q '{VLLM_SPEC}'")
    RESULTS["install"] = {"spec": VLLM_SPEC, "rc": code, "tail": out[-1500:]}
    code, out = sh(f"{sys.executable} -c 'import vllm, torch; print(vllm.__version__, torch.__version__)'")
    RESULTS["versions"] = out.strip()[-300:]
    BACKEND = os.environ.get("VLLM_BACKEND") or None
    save()
    with open(f"{WORK}/prefix.txt") as handle:      # written by bench.py's header
        prefix = handle.read()

    server, info = start_server("prefix-on")
    RESULTS["runs"].append(info)
    save()
    fallbacks = [("backend", "TRITON_ATTN"), ("backend", "FLEX_ATTENTION"), ("version", "vllm==0.30.0"),
                 ("version", "vllm==0.20.0"), ("version", "vllm==0.10.2")]
    while server is None and fallbacks:
        # the spike's plan, in case the newest vLLM won't serve on a T4: other attention backends, then older vLLMs
        kind, value = fallbacks.pop(0)
        if kind == "backend":
            BACKEND = value
        else:
            BACKEND = None
            code, out = sh(f"{sys.executable} -m pip install -q '{value}'")
            RESULTS.setdefault("fallback_installs", []).append({"spec": value, "rc": code, "tail": out[-800:]})
            code, out = sh(f"{sys.executable} -c 'import vllm, torch; print(vllm.__version__, torch.__version__)'")
            RESULTS["versions"] = out.strip()[-300:]
        server, info = start_server(f"prefix-on ({value})")
        RESULTS["runs"].append(info)
        save()
    if server is None:
        RESULTS["verdict"] = "the server did not start with any vLLM we tried"
        save()
        return
    info["label"] = "prefix-on"
    RESULTS["verdict"] = f"served with {RESULTS['versions']}, backend {BACKEND or 'default'}"
    asyncio.run(load(2, 4, prefix))                        # warm-up, not recorded
    info["load"] = [asyncio.run(load(users, max(8, users * 2), prefix)) for users in [1, 4, 16, 64]]
    info["load_unique_prefix"] = [asyncio.run(load(users, max(8, users * 2), prefix, unique_prefix=True))
                                  for users in [1, 16]]
    info["single_copy"] = asyncio.run(single(prefix, COPY_TASK))
    info["single_free"] = asyncio.run(single(prefix, FREE_TASK))
    save()
    info["gateway"] = asyncio.run(gateway_demo(server))
    stop_server(server)
    save()

    server, info = start_server("prefix-off", ["--no-enable-prefix-caching"])
    RESULTS["runs"].append(info)
    if server is not None:
        asyncio.run(load(2, 4, prefix))
        info["load"] = [asyncio.run(load(users, max(8, users * 2), prefix)) for users in [1, 16]]
        stop_server(server)
    save()

    specs = [("ngram", {"method": "ngram", "num_speculative_tokens": 4, "prompt_lookup_max": 4,
                        "prompt_lookup_min": 2}),
             ("draft", {"method": "draft_model", "model": DRAFT, "num_speculative_tokens": 4}),
             ("draft-legacy", {"model": DRAFT, "num_speculative_tokens": 4})]
    for label, spec in specs:
        if label == "draft-legacy" and any(run.get("label") == "spec-draft" and "error" not in run
                                           for run in RESULTS["runs"]):
            continue
        server, info = start_server(f"spec-{label}", ["--speculative-config", json.dumps(spec)])
        RESULTS["runs"].append(info)
        if server is not None:
            asyncio.run(load(1, 2, prefix))
            info["single_copy"] = asyncio.run(single(prefix, COPY_TASK))
            info["single_free"] = asyncio.run(single(prefix, FREE_TASK))
            info["load"] = [asyncio.run(load(16, 32, prefix))]
            stop_server(server)
        save()
    RESULTS["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    save()


if __name__ == "__main__":
    main()
