"""Local video fixtures shared by the renderer and shot analysis tests."""
import av


def rotate_phone_video(source, target):
    """Remux a silent landscape clip with a 90-degree display matrix."""
    # FFmpeg versions differ in how they handle the legacy rotate metadata tag.
    # Keep the coded pixels unchanged so the reader must honor the matrix.
    with av.open(str(source)) as reader, av.open(str(target), "w") as writer:
        video = reader.streams.video[0]
        output = writer.add_stream_from_template(video)
        output.set_display_rotation(90)
        for packet in reader.demux(video):
            if packet.dts is not None:
                packet.stream = output
                writer.mux(packet)
    with av.open(str(target)) as check:
        if next(check.decode(video=0)).rotation != 90:
            raise AssertionError("Missing display rotation on the phone fixture")
