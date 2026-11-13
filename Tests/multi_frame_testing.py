import time
import numpy as np
from pypylon import pylon as py


def align_to_increment(val, inc, min_val, max_val):
    """Snaps value to the nearest valid integer multiple of inc within [min_val, max_val]."""
    val = max(min_val, min(val, max_val))
    remainder = val % inc
    if remainder != 0:
        val = val - remainder  # Snap down to stay safe
    return int(val)


def test_roi_averaged_acquisition(
    target_width=600, target_height=1600, num_frames=10, timeout_ms=1000
):
    tl_factory = py.TlFactory.GetInstance()
    devices = tl_factory.EnumerateDevices()
    if not devices:
        print("[-] No camera detected.")
        return

    cam = py.InstantCamera(tl_factory.CreateFirstDevice())
    cam.Open()

    try:
        # 1. Reset Offsets to 0 first to prevent out-of-bounds error on dimension change
        cam.OffsetX.SetValue(0)
        cam.OffsetY.SetValue(0)

        # 2. Query hardware constraints for dimensions
        w_inc = cam.Width.GetInc()
        w_min = cam.Width.GetMin()
        w_max = cam.Width.GetMax()

        h_inc = cam.Height.GetInc()
        h_min = cam.Height.GetMin()
        h_max = cam.Height.GetMax()

        # Align dimensions to hardware step size
        applied_w = align_to_increment(target_width, w_inc, w_min, w_max)
        applied_h = align_to_increment(target_height, h_inc, h_min, h_max)

        cam.Width.SetValue(applied_w)
        cam.Height.SetValue(applied_h)

        # 3. Query hardware constraints for offsets and center the ROI
        ox_inc = cam.OffsetX.GetInc()
        ox_max = cam.OffsetX.GetMax()
        raw_ox = (w_max - applied_w) // 2
        applied_ox = align_to_increment(raw_ox, ox_inc, 0, ox_max)

        oy_inc = cam.OffsetY.GetInc()
        oy_max = cam.OffsetY.GetMax()
        raw_oy = (h_max - applied_h) // 2
        applied_oy = align_to_increment(raw_oy, oy_inc, 0, oy_max)

        cam.OffsetX.SetValue(applied_ox)
        cam.OffsetY.SetValue(applied_oy)

        # Print effective geometry
        max_fps = cam.ResultingFrameRate.GetValue()
        print(
            f"[+] ROI Configured: Width={cam.Width.GetValue()} (requested {target_width}), "
            f"Height={cam.Height.GetValue()} (requested {target_height})"
        )
        print(
            f"[+] Offsets: OffsetX={cam.OffsetX.GetValue()}, OffsetY={cam.OffsetY.GetValue()}"
        )
        print(f"[+] Sensor Resulting FPS at this ROI: {max_fps:.2f} fps")

        # 4. Acquire and Average N frames
        print(
            f"[+] Grabbing and stacking {num_frames} frames via GrabStrategy_OneByOne..."
        )

        accum_frame = np.zeros((applied_h, applied_w), dtype=np.float32)
        grabbed_count = 0

        t0 = time.perf_counter()
        cam.StartGrabbingMax(num_frames, py.GrabStrategy_OneByOne)

        while cam.IsGrabbing():
            res = cam.RetrieveResult(timeout_ms, py.TimeoutHandling_ThrowException)
            if res.GrabSucceeded():
                accum_frame += res.Array
                grabbed_count += 1
            res.Release()

        elapsed = time.perf_counter() - t0

        if grabbed_count == num_frames:
            mean_frame = accum_frame / float(num_frames)
            actual_fps = num_frames / elapsed
            print(
                f"[+] Success: {grabbed_count} frames captured and stacked in {elapsed * 1000:.1f} ms"
            )
            print(
                f"    Effective acquisition rate: {actual_fps:.2f} fps (Theoretical max: {max_fps:.2f} fps)"
            )
            print(
                f"    Output array shape: {mean_frame.shape}, dtype: {mean_frame.dtype}"
            )
            print(
                f"    Pixel stats -> Min: {mean_frame.min():.2f}, Max: {mean_frame.max():.2f}, Mean: {mean_frame.mean():.2f}"
            )
            return mean_frame
        else:
            print(f"[-] Grabbed only {grabbed_count}/{num_frames} frames.")
            return None

    except Exception as e:
        print(f"[-] Acquisition failed: {e}")
        return None

    finally:
        cam.Close()


if __name__ == "__main__":
    # Test with target 600 (X) x 1600 (Y)
    test_roi_averaged_acquisition(
        target_width=1600, target_height=600, num_frames=64
    )